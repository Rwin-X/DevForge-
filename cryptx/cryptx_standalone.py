#!/usr/bin/env python3
"""cryptx - fast authenticated encryption CLI in a single file.

AES-256-GCM / ChaCha20-Poly1305, scrypt passwords, RSA-OAEP hybrid mode,
encrypted key vault, streaming for any file size.

GENERATED FILE - edit src/cryptx/ and run: python packaging/make_single_file.py

Requires:  pip install cryptography      (Python 3.9+)
Usage:     python cryptx_standalone.py --help
"""
from __future__ import annotations

__version__ = "1.0.0"

# ======================= core =======================
import hashlib
import os
import struct
from dataclasses import dataclass
from typing import BinaryIO, Callable, Optional, Tuple

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM, ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b"CRYX"
VERSION = 1

CIPHER_AES = 1
CIPHER_CHACHA = 2
ALGOS = {CIPHER_AES: "AES-256-GCM", CIPHER_CHACHA: "ChaCha20-Poly1305"}
CIPHERS = {"aes": CIPHER_AES, "chacha": CIPHER_CHACHA}

MODE_KEY = 0
MODE_PASSWORD = 1
MODE_RSA = 2
MODES = {MODE_KEY: "key", MODE_PASSWORD: "password", MODE_RSA: "rsa-hybrid"}

KEY_LEN = 32
TAG_LEN = 16
SALT_LEN = 16
NONCE_PREFIX_LEN = 8
DEFAULT_CHUNK_LOG2 = 20  # 1 MiB
SCRYPT_N_LOG2 = 17  # 128 MiB, OWASP-recommended minimum class
SCRYPT_R = 8
SCRYPT_P = 1
_HKDF_INFO = b"cryptx file key v1"


class CryptxError(Exception):
    """Any user-facing failure (bad key, corrupt file, bad input...)."""


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------
def read_full(f: BinaryIO, n: int) -> bytes:
    """Read up to n bytes, looping until n bytes or EOF."""
    buf = f.read(n)
    if buf is None:
        return b""
    if len(buf) == n or not buf:
        return buf
    parts = [buf]
    got = len(buf)
    while got < n:
        more = f.read(n - got)
        if not more:
            break
        parts.append(more)
        got += len(more)
    return b"".join(parts)


def _read_exact(f: BinaryIO, n: int) -> bytes:
    data = read_full(f, n)
    if len(data) != n:
        raise CryptxError("file is truncated or not a cryptx file")
    return data


def _aead(algo: int, key: bytes):
    if algo == CIPHER_AES:
        return AESGCM(key)
    if algo == CIPHER_CHACHA:
        return ChaCha20Poly1305(key)
    raise CryptxError(f"unknown cipher id {algo}")


def _oaep() -> padding.OAEP:
    return padding.OAEP(
        mgf=padding.MGF1(algorithm=hashes.SHA256()),
        algorithm=hashes.SHA256(),
        label=None,
    )


def derive_password_key(password: bytes, salt: bytes, n_log2: int, r: int, p: int) -> bytes:
    return Scrypt(salt=salt, length=KEY_LEN, n=1 << n_log2, r=r, p=p).derive(password)


def _derive_from_key(key: bytes, salt: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=KEY_LEN, salt=salt, info=_HKDF_INFO).derive(key)


# --------------------------------------------------------------------------
# header
# --------------------------------------------------------------------------
@dataclass
class Header:
    algo: int
    mode: int
    chunk_log2: int
    nonce_prefix: bytes
    salt: bytes = b""
    n_log2: int = 0
    r: int = 0
    p: int = 0
    wrapped_key: bytes = b""

    @property
    def cipher_name(self) -> str:
        return ALGOS[self.algo]

    @property
    def chunk_size(self) -> int:
        return 1 << self.chunk_log2

    def pack(self) -> bytes:
        out = MAGIC + struct.pack(">BBBB", VERSION, self.algo, self.mode, self.chunk_log2)
        out += self.nonce_prefix
        if self.mode == MODE_KEY:
            out += self.salt
        elif self.mode == MODE_PASSWORD:
            out += struct.pack(">BBB", self.n_log2, self.r, self.p) + self.salt
        elif self.mode == MODE_RSA:
            out += struct.pack(">H", len(self.wrapped_key)) + self.wrapped_key
        return out

    @classmethod
    def read(cls, src: BinaryIO, prefix: bytes = b"") -> "Header":
        if len(prefix) > 4:
            raise CryptxError("internal error: prefix too long")
        head = prefix + _read_exact(src, 4 - len(prefix))
        if head != MAGIC:
            raise CryptxError("not a cryptx file (bad magic)")
        version, algo, mode, chunk_log2 = struct.unpack(">BBBB", _read_exact(src, 4))
        if version != VERSION:
            raise CryptxError(f"unsupported format version {version}")
        if algo not in ALGOS:
            raise CryptxError(f"unknown cipher id {algo}")
        if mode not in MODES:
            raise CryptxError(f"unknown mode id {mode}")
        if not 12 <= chunk_log2 <= 26:
            raise CryptxError("invalid chunk size in header")
        h = cls(algo, mode, chunk_log2, _read_exact(src, NONCE_PREFIX_LEN))
        if mode == MODE_KEY:
            h.salt = _read_exact(src, SALT_LEN)
        elif mode == MODE_PASSWORD:
            h.n_log2, h.r, h.p = struct.unpack(">BBB", _read_exact(src, 3))
            # sanity limits so a hostile header cannot exhaust memory/CPU
            if not (10 <= h.n_log2 <= 20 and 1 <= h.r <= 16 and 1 <= h.p <= 4):
                raise CryptxError("invalid or unsafe scrypt parameters in header")
            h.salt = _read_exact(src, SALT_LEN)
        else:
            (wl,) = struct.unpack(">H", _read_exact(src, 2))
            if not 1 <= wl <= 1024:
                raise CryptxError("invalid wrapped-key length in header")
            h.wrapped_key = _read_exact(src, wl)
        return h


# --------------------------------------------------------------------------
# key material helpers
# --------------------------------------------------------------------------
def generate_sym_key() -> bytes:
    return os.urandom(KEY_LEN)


def generate_rsa_pem(bits: int = 3072) -> bytes:
    if bits not in (2048, 3072, 4096):
        raise CryptxError("RSA size must be 2048, 3072 or 4096")
    key = rsa.generate_private_key(public_exponent=65537, key_size=bits)
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


def is_pem(data: bytes) -> bool:
    return data.lstrip()[:11] == b"-----BEGIN "


def parse_sym_key(data: bytes) -> bytes:
    """Accept 32 raw bytes, 64 hex chars, or base64/base64url text."""
    import base64
    import binascii

    if len(data) == KEY_LEN:
        return data
    text = data.strip()
    try:
        if len(text) == KEY_LEN * 2:
            key = bytes.fromhex(text.decode("ascii"))
        else:
            pad = b"=" * (-len(text) % 4)
            key = base64.urlsafe_b64decode(text + pad)
    except (ValueError, binascii.Error, UnicodeDecodeError):
        raise CryptxError("key must be 32 bytes (raw, hex or base64)") from None
    if len(key) != KEY_LEN:
        raise CryptxError("key must be exactly 32 bytes (256 bit)")
    return key


PassphraseCb = Optional[Callable[[], bytes]]


def load_private_key(pem: bytes, passphrase_cb: PassphraseCb = None) -> rsa.RSAPrivateKey:
    try:
        try:
            key = serialization.load_pem_private_key(pem, None)
        except TypeError:
            if passphrase_cb is None:
                raise CryptxError("private key is passphrase-protected") from None
            key = serialization.load_pem_private_key(pem, passphrase_cb())
    except (ValueError, TypeError) as e:
        raise CryptxError(f"cannot load private key: {e}") from None
    if not isinstance(key, rsa.RSAPrivateKey):
        raise CryptxError("only RSA keys are supported")
    return key


def load_public_key(pem: bytes, passphrase_cb: PassphraseCb = None) -> rsa.RSAPublicKey:
    """Load an RSA public key; a private-key PEM is accepted too."""
    try:
        key = serialization.load_pem_public_key(pem)
    except ValueError:
        return load_private_key(pem, passphrase_cb).public_key()
    if not isinstance(key, rsa.RSAPublicKey):
        raise CryptxError("only RSA keys are supported")
    return key


def public_pem(pub: rsa.RSAPublicKey) -> bytes:
    return pub.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )


def private_pem(priv: rsa.RSAPrivateKey) -> bytes:
    return priv.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


def fingerprint_sym(key: bytes) -> str:
    return hashlib.sha256(b"cryptx-fp\x00" + key).hexdigest()[:16]


def fingerprint_public(pub: rsa.RSAPublicKey) -> str:
    der = pub.public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return hashlib.sha256(der).hexdigest()[:16]


# --------------------------------------------------------------------------
# encryption / decryption
# --------------------------------------------------------------------------
def prepare_encryption(
    algo: int = CIPHER_AES,
    *,
    key: Optional[bytes] = None,
    password: Optional[bytes] = None,
    public_key: Optional[rsa.RSAPublicKey] = None,
    chunk_log2: int = DEFAULT_CHUNK_LOG2,
    scrypt_n_log2: int = SCRYPT_N_LOG2,
) -> Tuple[Header, bytes]:
    """Create a fresh header and the per-file key for exactly one credential."""
    if sum(x is not None for x in (key, password, public_key)) != 1:
        raise CryptxError("exactly one of key / password / public_key is required")
    if algo not in ALGOS:
        raise CryptxError(f"unknown cipher id {algo}")
    if not 12 <= chunk_log2 <= 26:
        raise CryptxError("chunk_log2 must be between 12 and 26")
    prefix = os.urandom(NONCE_PREFIX_LEN)

    if key is not None:
        if len(key) != KEY_LEN:
            raise CryptxError("key must be exactly 32 bytes")
        salt = os.urandom(SALT_LEN)
        return Header(algo, MODE_KEY, chunk_log2, prefix, salt=salt), _derive_from_key(key, salt)

    if password is not None:
        if not password:
            raise CryptxError("empty password is not allowed")
        salt = os.urandom(SALT_LEN)
        header = Header(
            algo, MODE_PASSWORD, chunk_log2, prefix,
            salt=salt, n_log2=scrypt_n_log2, r=SCRYPT_R, p=SCRYPT_P,
        )
        return header, derive_password_key(password, salt, scrypt_n_log2, SCRYPT_R, SCRYPT_P)

    file_key = os.urandom(KEY_LEN)
    wrapped = public_key.encrypt(file_key, _oaep())  # type: ignore[union-attr]
    return Header(algo, MODE_RSA, chunk_log2, prefix, wrapped_key=wrapped), file_key


def unlock_key(
    header: Header,
    *,
    key: Optional[bytes] = None,
    password: Optional[bytes] = None,
    private_key: Optional[rsa.RSAPrivateKey] = None,
) -> bytes:
    """Recover the per-file key from a parsed header + the right credential."""
    if header.mode == MODE_KEY:
        if key is None:
            raise CryptxError("this file was encrypted with a key (use -k NAME or -K FILE)")
        if len(key) != KEY_LEN:
            raise CryptxError("key must be exactly 32 bytes")
        return _derive_from_key(key, header.salt)
    if header.mode == MODE_PASSWORD:
        if password is None:
            raise CryptxError("this file was encrypted with a password")
        return derive_password_key(password, header.salt, header.n_log2, header.r, header.p)
    if private_key is None:
        raise CryptxError("this file was encrypted for an RSA key (use -k NAME or -K private.pem)")
    try:
        file_key = private_key.decrypt(header.wrapped_key, _oaep())
    except ValueError:
        raise CryptxError("cannot unwrap file key: wrong private key") from None
    if len(file_key) != KEY_LEN:
        raise CryptxError("corrupt wrapped key")
    return file_key


def _nonce(prefix: bytes, counter: int) -> bytes:
    if counter >= 1 << 32:
        raise CryptxError("file too large for one container")
    return prefix + struct.pack(">I", counter)


def encrypt_body(src: BinaryIO, dst: BinaryIO, header: Header, file_key: bytes) -> int:
    """Write header + encrypted chunks. Returns plaintext byte count."""
    aad = header.pack()
    dst.write(aad)
    aead = _aead(header.algo, file_key)
    size = header.chunk_size
    total = 0
    counter = 0
    cur = read_full(src, size)
    while True:
        nxt = read_full(src, size)  # look-ahead tells us which chunk is last
        final = not nxt
        dst.write(aead.encrypt(_nonce(header.nonce_prefix, counter), cur,
                               aad + (b"\x01" if final else b"\x00")))
        total += len(cur)
        if final:
            return total
        cur = nxt
        counter += 1


def decrypt_body(src: BinaryIO, dst: BinaryIO, header: Header, file_key: bytes) -> int:
    """Authenticate + decrypt chunks after the header. Returns plaintext size."""
    aad = header.pack()
    aead = _aead(header.algo, file_key)
    ct_size = header.chunk_size + TAG_LEN
    total = 0
    counter = 0
    cur = read_full(src, ct_size)
    if len(cur) < TAG_LEN:
        raise CryptxError("file is truncated")
    while True:
        nxt = read_full(src, ct_size)
        final = not nxt
        try:
            plain = aead.decrypt(_nonce(header.nonce_prefix, counter), cur,
                                 aad + (b"\x01" if final else b"\x00"))
        except InvalidTag:
            raise CryptxError(
                "authentication failed: wrong key/password, or the file is corrupted, "
                "truncated or tampered with"
            ) from None
        dst.write(plain)
        total += len(plain)
        if final:
            return total
        cur = nxt
        counter += 1


def encrypt_stream(src: BinaryIO, dst: BinaryIO, *, algo: int = CIPHER_AES, **cred) -> int:
    """High-level: encrypt src -> dst. cred = key= | password= | public_key= ."""
    chunk_log2 = cred.pop("chunk_log2", DEFAULT_CHUNK_LOG2)
    scrypt_n_log2 = cred.pop("scrypt_n_log2", SCRYPT_N_LOG2)
    header, file_key = prepare_encryption(
        algo, chunk_log2=chunk_log2, scrypt_n_log2=scrypt_n_log2, **cred
    )
    return encrypt_body(src, dst, header, file_key)


def decrypt_stream(src: BinaryIO, dst: BinaryIO, *, prefix: bytes = b"", **cred) -> int:
    """High-level: decrypt src -> dst. cred = key= | password= | private_key= ."""
    header = Header.read(src, prefix)
    return decrypt_body(src, dst, header, unlock_key(header, **cred))

# ======================= vault =======================
import json
import os
import re
import struct
import tempfile
import time
from pathlib import Path
from typing import Dict, List

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


VAULT_MAGIC = b"CRYV"
VAULT_VERSION = 1
NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
TYPES = ("sym", "rsa", "pub")


def default_vault_path() -> Path:
    home = os.environ.get("CRYPTX_HOME")
    base = Path(home) if home else Path.home() / ".cryptx"
    return base / "vault.cryx"


class Vault:
    def __init__(self, path: Path, key: bytes, salt: bytes, n_log2: int, entries: Dict[str, dict]):
        self.path = path
        self._key = key
        self._salt = salt
        self._n_log2 = n_log2
        self._entries = entries

    # ---- lifecycle -------------------------------------------------------
    @staticmethod
    def exists(path: Path) -> bool:
        return path.is_file()

    @classmethod
    def open(cls, path: Path, password: bytes, n_log2: int = SCRYPT_N_LOG2) -> "Vault":
        """Unlock an existing vault, or start a new (unsaved) one."""
        if not path.exists():
            salt = os.urandom(SALT_LEN)
            key = derive_password_key(password, salt, n_log2, SCRYPT_R, SCRYPT_P)
            return cls(path, key, salt, n_log2, {})

        blob = path.read_bytes()
        hdr_len = 4 + 1 + 3 + SALT_LEN + 12
        if len(blob) < hdr_len + TAG_LEN or blob[:4] != VAULT_MAGIC:
            raise CryptxError(f"{path} is not a cryptx vault")
        if blob[4] != VAULT_VERSION:
            raise CryptxError("unsupported vault version")
        n_log2, r, p = struct.unpack(">BBB", blob[5:8])
        if not (10 <= n_log2 <= 20 and 1 <= r <= 16 and 1 <= p <= 4):
            raise CryptxError("invalid scrypt parameters in vault")
        salt = blob[8:8 + SALT_LEN]
        nonce = blob[8 + SALT_LEN:hdr_len]
        aad = blob[:8 + SALT_LEN]
        key = derive_password_key(password, salt, n_log2, r, p)
        try:
            plain = AESGCM(key).decrypt(nonce, blob[hdr_len:], aad)
        except InvalidTag:
            raise CryptxError("wrong master password (or vault is corrupted)") from None
        data = json.loads(plain)
        return cls(path, key, salt, n_log2, data.get("keys", {}))

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.path.parent, 0o700)
        except OSError:
            pass
        aad = (VAULT_MAGIC + struct.pack(">BBBB", VAULT_VERSION, self._n_log2,
                                         SCRYPT_R, SCRYPT_P) + self._salt)
        nonce = os.urandom(12)
        plain = json.dumps({"keys": self._entries}, sort_keys=True).encode()
        blob = aad + nonce + AESGCM(self._key).encrypt(nonce, plain, aad)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".vault-", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(blob)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def change_password(self, new_password: bytes) -> None:
        self._salt = os.urandom(SALT_LEN)
        self._key = derive_password_key(
            new_password, self._salt, self._n_log2, SCRYPT_R, SCRYPT_P
        )
        self.save()

    # ---- entries ---------------------------------------------------------
    @staticmethod
    def check_name(name: str) -> None:
        if not NAME_RE.match(name):
            raise CryptxError("key name must be 1-64 chars of letters, digits, '.', '_' or '-'")

    def has(self, name: str) -> bool:
        return name in self._entries

    def get(self, name: str) -> dict:
        try:
            return self._entries[name]
        except KeyError:
            raise CryptxError(f"no key named '{name}' in the vault") from None

    def put(self, name: str, type_: str, data: str, note: str = "") -> None:
        self.check_name(name)
        if type_ not in TYPES:
            raise CryptxError(f"bad key type {type_}")
        self._entries[name] = {
            "type": type_,
            "data": data,
            "note": note,
            "created": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()) + " UTC",
        }

    def delete(self, name: str) -> None:
        self.get(name)
        del self._entries[name]

    def names(self) -> List[str]:
        return sorted(self._entries)

# ======================== cli ========================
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
        return fingerprint_sym(base64.b64decode(entry["data"]))
    if entry["type"] == "rsa":
        return fingerprint_public(load_private_key(entry["data"].encode()).public_key())
    return fingerprint_public(load_public_key(entry["data"].encode()))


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
    head = read_full(f, 4)
    if head == MAGIC:
        return f, head
    raw = head + f.read()
    try:
        decoded = base64.b64decode(raw)
    except (binascii.Error, ValueError):
        raise CryptxError("not a cryptx file (bad magic)") from None
    if decoded[:4] != MAGIC:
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
        return {"public_key": load_public_key(entry["data"].encode())}
    if args.keyfile:
        data = Path(args.keyfile).read_bytes()
        if is_pem(data):
            return {"public_key": load_public_key(data, passphrase_cb)}
        return {"key": parse_sym_key(data)}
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

    def unlock(self, header: Header) -> bytes:
        a = self.args
        if header.mode == MODE_PASSWORD:
            if a.key or a.keyfile:
                raise CryptxError("this file is password-encrypted; use -p / -P, not a key")
            if self._password is None:
                self._password = (
                    _read_password_file(a.password_file) if a.password_file
                    else ask_password("Password: ", env="CRYPTX_PASSWORD")
                )
            return unlock_key(header, password=self._password)

        if a.password or a.password_file:
            raise CryptxError("this file was not encrypted with a password; use -k / -K")

        if header.mode == MODE_KEY:
            if a.key:
                entry = self._entry()
                if entry["type"] != "sym":
                    raise CryptxError(f"key '{a.key}' is not a symmetric key")
                return unlock_key(header, key=base64.b64decode(entry["data"]))
            if a.keyfile:
                return unlock_key(header, key=parse_sym_key(Path(a.keyfile).read_bytes()))
            raise CryptxError("this file needs a key: use -k NAME or -K FILE")

        # RSA hybrid
        if a.key:
            entry = self._entry()
            if entry["type"] != "rsa":
                raise CryptxError(f"key '{a.key}' has no private part (type: {entry['type']})")
            priv = load_private_key(entry["data"].encode())
        elif a.keyfile:
            priv = load_private_key(Path(a.keyfile).read_bytes(), passphrase_cb)
        else:
            raise CryptxError("this file needs an RSA private key: use -k NAME or -K private.pem")
        return unlock_key(header, private_key=priv)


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
                n = encrypt_stream(src, buf, algo=algo, **cred)
                with open_output(dest, args.force) as out:
                    out.write(base64.b64encode(buf.getvalue()) + b"\n")
            else:
                with open_output(dest, args.force, allow_tty=False) as out:
                    n = encrypt_stream(src, out, algo=algo, **cred)
    finally:
        if tmp_tar:
            with contextlib.suppress(OSError):
                os.unlink(tmp_tar)

    _summary(args, item if item != "-" else "<stdin>", dest or "<stdout>", n, t0, ALGOS[algo])

    if args.rm and removable is not None:
        if removable.is_dir():
            shutil.rmtree(removable)
        else:
            removable.unlink()
        if not args.quiet:
            eprint(f"removed {removable} (plain delete, NOT a secure wipe)")


def cmd_encrypt(args: argparse.Namespace) -> int:
    algo = CIPHERS[args.cipher]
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
        encrypt_stream(io.BytesIO(args.text.encode()), buf, algo=algo, **cred)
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
            header = Header.read(src, prefix)
            file_key = creds.unlock(header)
            with open_output(dest, args.force) as out:
                n = decrypt_body(src, out, header, file_key)
        _summary(args, label if label != "-" else "<stdin>", dest or "<stdout>", n, t0,
                 header.cipher_name)
        if args.rm and item not in (None, "-"):
            Path(item).unlink()
    return 0


def cmd_info(args: argparse.Namespace) -> int:
    for item in args.inputs:
        with open_input(item) as f:
            src, prefix = prepare_cipher_source(f)
            h = Header.read(src, prefix)
        info = {
            "file": item,
            "format": f"CRYX v{VERSION}",
            "cipher": h.cipher_name,
            "protection": MODES[h.mode],
            "chunk_size": h.chunk_size,
        }
        if h.mode == MODE_PASSWORD:
            info["kdf"] = f"scrypt N=2^{h.n_log2} r={h.r} p={h.p}"
        if h.mode == MODE_RSA:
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
        data = base64.b64encode(generate_sym_key()).decode()
    else:
        eprint(f"Generating RSA-{args.bits} key...")
        data = generate_rsa_pem(args.bits).decode()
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
        pub = load_public_key(e["data"].encode())
        print()
        sys.stdout.write(public_pem(pub).decode())
    return 0


def keys_export(args: argparse.Namespace) -> int:
    e = open_vault(create=False).get(args.name)
    private = True
    if e["type"] == "sym":
        if args.public:
            raise CryptxError("--public only applies to RSA keys")
        data = (e["data"] + "\n").encode()
    elif args.public or e["type"] == "pub":
        data = public_pem(load_public_key(e["data"].encode()))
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
    if is_pem(data):
        try:
            pub = load_public_key(data)  # may prompt if it is an encrypted private key
            is_private = b"PRIVATE" in data
        except CryptxError:
            raise
        if is_private:
            priv = load_private_key(data, passphrase_cb)
            type_, stored = "rsa", private_pem(priv).decode()
        else:
            type_, stored = "pub", public_pem(pub).decode()
    else:
        type_, stored = "sym", base64.b64encode(parse_sym_key(data)).decode()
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
    e.add_argument("-c", "--cipher", choices=sorted(CIPHERS), default="aes",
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


if __name__ == "__main__":
    sys.exit(main())
