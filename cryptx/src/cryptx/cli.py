"""cryptx command line interface."""
from __future__ import annotations

import argparse
import base64
import binascii
import contextlib
import getpass
import hashlib
import io
import json
import os
import secrets
import shutil
import string
import sys
import tarfile
import tempfile
import time
from pathlib import Path
from typing import Any, BinaryIO, Dict, Iterator, List, Optional, Tuple

from . import __version__, core
from .core import CryptxError
from .vault import Vault, default_vault_path

EXT = ".cryx"


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def eprint(*a: Any) -> None:
    print(*a, file=sys.stderr)


def fmt_size(n: float) -> str:
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if n < 1024 or unit == "TiB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TiB"


def ask_password(prompt: str, *, confirm: bool = False, env: Optional[str] = None) -> bytes:
    if env and env in os.environ:
        pw = os.environ[env]
    else:
        pw = getpass.getpass(prompt)
        if confirm:
            if getpass.getpass("Confirm password: ") != pw:
                raise CryptxError("passwords do not match")
            if pw and len(pw) < 10:
                eprint("warning: short password; use 12+ characters or `cryptx genpass`")
    if not pw:
        raise CryptxError("empty password is not allowed")
    return pw.encode()


def passphrase_cb() -> bytes:
    return getpass.getpass("Private key passphrase: ").encode()


def open_vault(*, create: bool) -> Vault:
    path = default_vault_path()
    if Vault.exists(path):
        pw = ask_password("Vault master password: ", env="CRYPTX_MASTER_PASSWORD")
    elif create:
        eprint(f"No vault yet - creating one at {path}")
        pw = ask_password("Choose a master password: ", confirm=True, env="CRYPTX_MASTER_PASSWORD")
    else:
        raise CryptxError("no vault yet - create a key first: cryptx keys gen NAME")
    return Vault.open(path, pw)


def entry_fingerprint(entry: dict) -> str:
    if entry["type"] == "sym":
        return core.fingerprint_sym(base64.b64decode(entry["data"]))
    if entry["type"] == "rsa":
        return core.fingerprint_public(core.load_private_key(entry["data"].encode()).public_key())
    return core.fingerprint_public(core.load_public_key(entry["data"].encode()))


@contextlib.contextmanager
def open_input(path: str) -> Iterator[BinaryIO]:
    if path == "-":
        yield sys.stdin.buffer
    else:
        try:
            with open(path, "rb") as f:
                yield f
        except IsADirectoryError:
            raise CryptxError(f"{path} is a directory") from None


@contextlib.contextmanager
def open_output(path: Optional[str], force: bool, allow_tty: bool = True) -> Iterator[BinaryIO]:
    """Write to stdout, or atomically to PATH (temp file + rename)."""
    if path is None or path == "-":
        if not allow_tty and sys.stdout.isatty():
            raise CryptxError(
                "refusing to write binary data to a terminal (use -o FILE or --armor)"
            )
        yield sys.stdout.buffer
        sys.stdout.buffer.flush()
        return
    dest = Path(path)
    if dest.exists() and not force:
        raise CryptxError(f"{dest} already exists (use -f to overwrite)")
    fd, tmp = tempfile.mkstemp(dir=str(dest.parent), prefix=".cryptx-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            yield f
        os.replace(tmp, dest)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def write_key_file(path: str, data: bytes, force: bool, private: bool = True) -> None:
    dest = Path(path)
    if dest.exists() and not force:
        raise CryptxError(f"{dest} already exists (use -f to overwrite)")
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(str(dest), flags, 0o600 if private else 0o644)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def make_tar(directory: Path) -> str:
    fd, tmp = tempfile.mkstemp(prefix="cryptx-", suffix=".tar.gz")
    os.close(fd)
    try:
        with tarfile.open(tmp, "w:gz") as tar:
            tar.add(str(directory), arcname=directory.name)
    except BaseException:
        os.unlink(tmp)
        raise
    return tmp


def prepare_cipher_source(f: BinaryIO) -> Tuple[BinaryIO, bytes]:
    """Return (stream, prefix) for binary or base64-armored input."""
    head = core.read_full(f, 4)
    if head == core.MAGIC:
        return f, head
    raw = head + f.read()
    try:
        decoded = base64.b64decode(raw)
    except (binascii.Error, ValueError):
        raise CryptxError("not a cryptx file (bad magic)") from None
    if decoded[:4] != core.MAGIC:
        raise CryptxError("not a cryptx file (bad magic)")
    return io.BytesIO(decoded), b""


# --------------------------------------------------------------------------
# credentials
# --------------------------------------------------------------------------
def _check_exclusive(args: argparse.Namespace) -> None:
    n = sum(bool(x) for x in (args.password, args.password_file, args.key, args.keyfile))
    if n > 1:
        raise CryptxError("choose only one of -p, -P, -k, -K")


def _read_password_file(path: str) -> bytes:
    pw = Path(path).read_bytes().rstrip(b"\r\n")
    if not pw:
        raise CryptxError("password file is empty")
    return pw


def encrypt_credential(args: argparse.Namespace) -> Dict[str, Any]:
    _check_exclusive(args)
    if args.key:
        entry = open_vault(create=False).get(args.key)
        if entry["type"] == "sym":
            return {"key": base64.b64decode(entry["data"])}
        return {"public_key": core.load_public_key(entry["data"].encode())}
    if args.keyfile:
        data = Path(args.keyfile).read_bytes()
        if core.is_pem(data):
            return {"public_key": core.load_public_key(data, passphrase_cb)}
        return {"key": core.parse_sym_key(data)}
    if args.password_file:
        return {"password": _read_password_file(args.password_file)}
    return {"password": ask_password("Password: ", confirm=True, env="CRYPTX_PASSWORD")}


class DecryptCredentials:
    """Lazily resolves the right credential once the file header is known."""

    def __init__(self, args: argparse.Namespace):
        _check_exclusive(args)
        self.args = args
        self._password: Optional[bytes] = None
        self._vault: Optional[Vault] = None

    def _entry(self) -> dict:
        if self._vault is None:
            self._vault = open_vault(create=False)
        return self._vault.get(self.args.key)

    def unlock(self, header: core.Header) -> bytes:
        a = self.args
        if header.mode == core.MODE_PASSWORD:
            if a.key or a.keyfile:
                raise CryptxError("this file is password-encrypted; use -p / -P, not a key")
            if self._password is None:
                self._password = (
                    _read_password_file(a.password_file) if a.password_file
                    else ask_password("Password: ", env="CRYPTX_PASSWORD")
                )
            return core.unlock_key(header, password=self._password)

        if a.password or a.password_file:
            raise CryptxError("this file was not encrypted with a password; use -k / -K")

        if header.mode == core.MODE_KEY:
            if a.key:
                entry = self._entry()
                if entry["type"] != "sym":
                    raise CryptxError(f"key '{a.key}' is not a symmetric key")
                return core.unlock_key(header, key=base64.b64decode(entry["data"]))
            if a.keyfile:
                return core.unlock_key(header, key=core.parse_sym_key(Path(a.keyfile).read_bytes()))
            raise CryptxError("this file needs a key: use -k NAME or -K FILE")

        # RSA hybrid
        if a.key:
            entry = self._entry()
            if entry["type"] != "rsa":
                raise CryptxError(f"key '{a.key}' has no private part (type: {entry['type']})")
            priv = core.load_private_key(entry["data"].encode())
        elif a.keyfile:
            priv = core.load_private_key(Path(a.keyfile).read_bytes(), passphrase_cb)
        else:
            raise CryptxError("this file needs an RSA private key: use -k NAME or -K private.pem")
        return core.unlock_key(header, private_key=priv)


# --------------------------------------------------------------------------
# commands: encrypt / decrypt / info
# --------------------------------------------------------------------------
def _summary(args: argparse.Namespace, src: str, dst: str, n: int, t0: float, label: str) -> None:
    if args.quiet:
        return
    dt = max(time.perf_counter() - t0, 1e-9)
    eprint(f"OK  {src} -> {dst}  ({fmt_size(n)}, {label}, {fmt_size(n / dt)}/s)")


def _encrypt_item(item: str, args: argparse.Namespace, algo: int, cred: Dict[str, Any]) -> None:
    t0 = time.perf_counter()
    tmp_tar: Optional[str] = None
    src_path = item
    removable: Optional[Path] = None

    if item == "-":
        dest = args.output
    else:
        p = Path(item)
        if not p.exists():
            raise CryptxError(f"{item}: no such file or directory")
        removable = p
        if p.is_dir():
            absdir = Path(os.path.abspath(item))
            tmp_tar = make_tar(absdir)
            src_path = tmp_tar
            default_dest = str(absdir.parent / (absdir.name + ".tar.gz" + EXT))
        else:
            default_dest = item + EXT
        dest = args.output or default_dest

    try:
        with open_input(src_path) as src:
            if args.armor:
                buf = io.BytesIO()
                n = core.encrypt_stream(src, buf, algo=algo, **cred)
                with open_output(dest, args.force) as out:
                    out.write(base64.b64encode(buf.getvalue()) + b"\n")
            else:
                with open_output(dest, args.force, allow_tty=False) as out:
                    n = core.encrypt_stream(src, out, algo=algo, **cred)
    finally:
        if tmp_tar:
            with contextlib.suppress(OSError):
                os.unlink(tmp_tar)

    _summary(args, item if item != "-" else "<stdin>", dest or "<stdout>", n, t0, core.ALGOS[algo])

    if args.rm and removable is not None:
        if removable.is_dir():
            shutil.rmtree(removable)
        else:
            removable.unlink()
        if not args.quiet:
            eprint(f"removed {removable} (plain delete, NOT a secure wipe)")


def cmd_encrypt(args: argparse.Namespace) -> int:
    algo = core.CIPHERS[args.cipher]
    inputs: List[str] = list(args.inputs)
    if args.text is not None:
        if inputs:
            raise CryptxError("--text cannot be combined with input paths")
        args.armor = True
    elif not inputs:
        raise CryptxError("no input: give a path, '-' for stdin, or --text STRING")
    if args.output and len(inputs) > 1:
        raise CryptxError("-o works with a single input only")

    cred = encrypt_credential(args)

    if args.text is not None:
        buf = io.BytesIO()
        core.encrypt_stream(io.BytesIO(args.text.encode()), buf, algo=algo, **cred)
        token = base64.b64encode(buf.getvalue()) + b"\n"
        if args.output:
            with open_output(args.output, args.force) as out:
                out.write(token)
        else:
            sys.stdout.buffer.write(token)
            sys.stdout.buffer.flush()
        return 0

    for item in inputs:
        _encrypt_item(item, args, algo, cred)
    return 0


def _default_decrypt_name(item: str) -> str:
    return item[: -len(EXT)] if item.endswith(EXT) and len(item) > len(EXT) else item + ".dec"


def cmd_decrypt(args: argparse.Namespace) -> int:
    inputs: List[str] = list(args.inputs)
    if args.text is not None:
        if inputs:
            raise CryptxError("--text cannot be combined with input paths")
    elif not inputs:
        raise CryptxError("no input: give a path, '-' for stdin, or --text TOKEN")
    if args.output and len(inputs) > 1:
        raise CryptxError("-o works with a single input only")

    creds = DecryptCredentials(args)
    jobs: List[Tuple[Optional[str], str]] = (
        [(None, "<text>")] if args.text is not None else [(i, i) for i in inputs]
    )

    for item, label in jobs:
        t0 = time.perf_counter()
        if item is None:
            cm: Any = contextlib.nullcontext(io.BytesIO(args.text.encode()))
            dest = args.output
        else:
            cm = open_input(item)
            dest = args.output or (None if item == "-" else _default_decrypt_name(item))
        with cm as f:
            src, prefix = prepare_cipher_source(f)
            header = core.Header.read(src, prefix)
            file_key = creds.unlock(header)
            with open_output(dest, args.force) as out:
                n = core.decrypt_body(src, out, header, file_key)
        _summary(args, label if label != "-" else "<stdin>", dest or "<stdout>", n, t0,
                 header.cipher_name)
        if args.rm and item not in (None, "-"):
            Path(item).unlink()
    return 0


def cmd_info(args: argparse.Namespace) -> int:
    for item in args.inputs:
        with open_input(item) as f:
            src, prefix = prepare_cipher_source(f)
            h = core.Header.read(src, prefix)
        info = {
            "file": item,
            "format": f"CRYX v{core.VERSION}",
            "cipher": h.cipher_name,
            "protection": core.MODES[h.mode],
            "chunk_size": h.chunk_size,
        }
        if h.mode == core.MODE_PASSWORD:
            info["kdf"] = f"scrypt N=2^{h.n_log2} r={h.r} p={h.p}"
        if h.mode == core.MODE_RSA:
            info["rsa_modulus_bits"] = len(h.wrapped_key) * 8
        if args.json:
            print(json.dumps(info))
        else:
            for k, v in info.items():
                print(f"{k:<16}{v}")
            print()
    return 0


# --------------------------------------------------------------------------
# commands: keys
# --------------------------------------------------------------------------
def keys_gen(args: argparse.Namespace) -> int:
    Vault.check_name(args.name)
    vault = open_vault(create=True)
    if vault.has(args.name) and not args.force:
        raise CryptxError(f"key '{args.name}' already exists (use -f to replace)")
    if args.type == "sym":
        data = base64.b64encode(core.generate_sym_key()).decode()
    else:
        eprint(f"Generating RSA-{args.bits} key...")
        data = core.generate_rsa_pem(args.bits).decode()
    vault.put(args.name, args.type, data, args.note or "")
    vault.save()
    print(f"created {args.type} key '{args.name}'  fingerprint {entry_fingerprint(vault.get(args.name))}")
    return 0


def keys_list(args: argparse.Namespace) -> int:
    vault = open_vault(create=False)
    names = vault.names()
    if not names:
        print("(vault is empty)")
        return 0
    rows = [("NAME", "TYPE", "FINGERPRINT", "CREATED", "NOTE")]
    for n in names:
        e = vault.get(n)
        rows.append((n, e["type"], entry_fingerprint(e), e["created"], e.get("note", "")))
    widths = [max(len(r[i]) for r in rows) for i in range(5)]
    for r in rows:
        print("  ".join(c.ljust(w) for c, w in zip(r, widths)).rstrip())
    return 0


def keys_show(args: argparse.Namespace) -> int:
    e = open_vault(create=False).get(args.name)
    print(f"name        {args.name}")
    print(f"type        {e['type']}")
    print(f"fingerprint {entry_fingerprint(e)}")
    print(f"created     {e['created']}")
    if e.get("note"):
        print(f"note        {e['note']}")
    if e["type"] in ("rsa", "pub"):
        pub = core.load_public_key(e["data"].encode())
        print()
        sys.stdout.write(core.public_pem(pub).decode())
    return 0


def keys_export(args: argparse.Namespace) -> int:
    e = open_vault(create=False).get(args.name)
    private = True
    if e["type"] == "sym":
        if args.public:
            raise CryptxError("--public only applies to RSA keys")
        data = (e["data"] + "\n").encode()
    elif args.public or e["type"] == "pub":
        data = core.public_pem(core.load_public_key(e["data"].encode()))
        private = False
    else:
        data = e["data"].encode()
    if args.output:
        write_key_file(args.output, data, args.force, private=private)
        eprint(f"wrote {args.output}")
    else:
        if private and sys.stdout.isatty():
            eprint("warning: printing secret key material to the terminal")
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()
    return 0


def keys_import(args: argparse.Namespace) -> int:
    Vault.check_name(args.name)
    with open_input(args.file) as f:
        data = f.read()
    if core.is_pem(data):
        try:
            pub = core.load_public_key(data)  # may prompt if it is an encrypted private key
            is_private = b"PRIVATE" in data
        except CryptxError:
            raise
        if is_private:
            priv = core.load_private_key(data, passphrase_cb)
            type_, stored = "rsa", core.private_pem(priv).decode()
        else:
            type_, stored = "pub", core.public_pem(pub).decode()
    else:
        type_, stored = "sym", base64.b64encode(core.parse_sym_key(data)).decode()
    vault = open_vault(create=True)
    if vault.has(args.name) and not args.force:
        raise CryptxError(f"key '{args.name}' already exists (use -f to replace)")
    vault.put(args.name, type_, stored, args.note or "")
    vault.save()
    print(f"imported {type_} key '{args.name}'  fingerprint {entry_fingerprint(vault.get(args.name))}")
    return 0


def keys_delete(args: argparse.Namespace) -> int:
    vault = open_vault(create=False)
    vault.get(args.name)
    if not args.yes:
        ans = input(f"Delete key '{args.name}'? Files encrypted with it become unrecoverable. [y/N] ")
        if ans.strip().lower() != "y":
            print("aborted")
            return 1
    vault.delete(args.name)
    vault.save()
    print(f"deleted '{args.name}'")
    return 0


def keys_passwd(args: argparse.Namespace) -> int:
    vault = open_vault(create=False)
    new = ask_password("New master password: ", confirm=True, env="CRYPTX_NEW_MASTER_PASSWORD")
    vault.change_password(new)
    print("master password changed")
    return 0


def keys_path(args: argparse.Namespace) -> int:
    print(default_vault_path())
    return 0


# --------------------------------------------------------------------------
# commands: hash / genpass
# --------------------------------------------------------------------------
HASHES = {"sha256": "sha256", "sha512": "sha512", "sha3-256": "sha3_256", "blake2b": "blake2b"}


def cmd_hash(args: argparse.Namespace) -> int:
    for item in args.inputs:
        h = hashlib.new(HASHES[args.algo])
        with open_input(item) as f:
            while True:
                block = f.read(1 << 20)
                if not block:
                    break
                h.update(block)
        print(f"{h.hexdigest()}  {'-' if item == '-' else item}")
    return 0


def cmd_genpass(args: argparse.Namespace) -> int:
    if args.length < 8:
        raise CryptxError("length must be at least 8")
    pools = [string.ascii_lowercase, string.ascii_uppercase, string.digits]
    if not args.no_symbols:
        pools.append("!@#$%^&*()-_=+[]{}:,.?")
    alphabet = "".join(pools)
    for _ in range(args.count):
        while True:
            pw = "".join(secrets.choice(alphabet) for _ in range(args.length))
            if all(any(c in pool for c in pw) for pool in pools):
                break
        print(pw)
    return 0


# --------------------------------------------------------------------------
# parser
# --------------------------------------------------------------------------
def _add_cred_args(sp: argparse.ArgumentParser, decrypt: bool) -> None:
    g = sp.add_argument_group("credentials (default: ask for a password)")
    g.add_argument("-p", "--password", action="store_true",
                   help="password prompt (or env CRYPTX_PASSWORD)")
    g.add_argument("-P", "--password-file", metavar="FILE", help="read password from FILE")
    g.add_argument("-k", "--key", metavar="NAME", help="use a key saved in the vault")
    g.add_argument("-K", "--keyfile", metavar="FILE",
                   help="key file: 32-byte key (raw/hex/base64) or RSA PEM")


def _add_io_args(sp: argparse.ArgumentParser) -> None:
    sp.add_argument("-o", "--output", metavar="FILE", help="output file (default: derived name)")
    sp.add_argument("-f", "--force", action="store_true", help="overwrite existing output")
    sp.add_argument("--rm", action="store_true", help="delete the source after success (not a secure wipe)")
    sp.add_argument("-q", "--quiet", action="store_true", help="no status output")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="cryptx",
        description="Fast authenticated encryption for files, folders, pipes and text "
                    "(AES-256-GCM / ChaCha20-Poly1305, scrypt, RSA-OAEP hybrid).",
    )
    p.add_argument("-V", "--version", action="version", version=f"cryptx {__version__}")
    sub = p.add_subparsers(dest="command", metavar="<command>", required=True)

    e = sub.add_parser("encrypt", aliases=["enc"], help="encrypt files, folders, stdin or text")
    e.add_argument("inputs", nargs="*", metavar="PATH", help="files/folders, or '-' for stdin")
    e.add_argument("-t", "--text", metavar="STRING", help="encrypt a string; prints a base64 token")
    e.add_argument("-c", "--cipher", choices=sorted(core.CIPHERS), default="aes",
                   help="aes = AES-256-GCM (default), chacha = ChaCha20-Poly1305")
    e.add_argument("-a", "--armor", action="store_true", help="base64 text output (in-memory)")
    _add_io_args(e)
    _add_cred_args(e, decrypt=False)
    e.set_defaults(func=cmd_encrypt)

    d = sub.add_parser("decrypt", aliases=["dec"], help="decrypt files, stdin or text tokens")
    d.add_argument("inputs", nargs="*", metavar="PATH", help="files, or '-' for stdin")
    d.add_argument("-t", "--text", metavar="TOKEN", help="decrypt a base64 token")
    _add_io_args(d)
    _add_cred_args(d, decrypt=True)
    d.set_defaults(func=cmd_decrypt)

    i = sub.add_parser("info", help="show the header of an encrypted file (no key needed)")
    i.add_argument("inputs", nargs="+", metavar="PATH")
    i.add_argument("--json", action="store_true")
    i.set_defaults(func=cmd_info)

    k = sub.add_parser("keys", help="manage the encrypted key vault")
    ks = k.add_subparsers(dest="keys_command", metavar="<action>", required=True)

    g = ks.add_parser("gen", help="generate and save a new key")
    g.add_argument("name")
    g.add_argument("-t", "--type", choices=["sym", "rsa"], default="sym",
                   help="sym = 256-bit key (default), rsa = keypair")
    g.add_argument("-b", "--bits", type=int, default=3072, help="RSA size: 2048/3072/4096")
    g.add_argument("--note", help="free-text note")
    g.add_argument("-f", "--force", action="store_true")
    g.set_defaults(func=keys_gen)

    ks.add_parser("list", aliases=["ls"], help="list saved keys").set_defaults(func=keys_list)

    s = ks.add_parser("show", help="show key details (public PEM for RSA)")
    s.add_argument("name")
    s.set_defaults(func=keys_show)

    x = ks.add_parser("export", help="export a key (symmetric: base64, RSA: PEM)")
    x.add_argument("name")
    x.add_argument("-o", "--output", metavar="FILE")
    x.add_argument("--public", action="store_true", help="export only the public RSA key")
    x.add_argument("-f", "--force", action="store_true")
    x.set_defaults(func=keys_export)

    m = ks.add_parser("import", help="import a key file (symmetric, RSA private or public PEM)")
    m.add_argument("name")
    m.add_argument("file", help="path or '-' for stdin")
    m.add_argument("--note")
    m.add_argument("-f", "--force", action="store_true")
    m.set_defaults(func=keys_import)

    r = ks.add_parser("delete", aliases=["rm"], help="delete a saved key")
    r.add_argument("name")
    r.add_argument("-y", "--yes", action="store_true", help="do not ask for confirmation")
    r.set_defaults(func=keys_delete)

    ks.add_parser("passwd", help="change the vault master password").set_defaults(func=keys_passwd)
    ks.add_parser("path", help="print the vault location").set_defaults(func=keys_path)

    h = sub.add_parser("hash", help="checksum files (sha256, sha512, sha3-256, blake2b)")
    h.add_argument("inputs", nargs="+", metavar="PATH")
    h.add_argument("-a", "--algo", choices=sorted(HASHES), default="sha256")
    h.set_defaults(func=cmd_hash)

    w = sub.add_parser("genpass", help="generate strong random passwords")
    w.add_argument("-l", "--length", type=int, default=24)
    w.add_argument("-n", "--count", type=int, default=1)
    w.add_argument("--no-symbols", action="store_true")
    w.set_defaults(func=cmd_genpass)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args) or 0
    except CryptxError as e:
        eprint(f"cryptx: error: {e}")
        return 1
    except KeyboardInterrupt:
        eprint("\ncryptx: interrupted")
        return 130
    except BrokenPipeError:
        return 1
    except OSError as e:
        eprint(f"cryptx: error: {e}")
        return 1
