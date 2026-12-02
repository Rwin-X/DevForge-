"""Encryption core.

Design
------
* Cipher: AES-256-GCM (authenticated encryption).
* Key derivation: scrypt (memory-hard) with a random 16-byte salt per file. An optional
  key file is a second factor: its SHA-256 digest is mixed into the scrypt input.
* Large inputs: the plaintext stream is split into fixed-size chunks. Each chunk is
  sealed with its own nonce (8-byte random prefix + 4-byte big-endian counter).
* The whole header is authenticated as associated data for every chunk, and each
  chunk also authenticates a "final chunk" flag. Reordering, truncating, extending
  or modifying the data is therefore detected.
* A folder is stored as an uncompressed tar stream that is encrypted on the fly, so
  no plaintext archive is ever written to disk. On extraction, entry names are
  validated and only regular files and directories are created.
* Results are written to "<name>.part" and renamed on success, so a failed or
  cancelled run never leaves a partial result under the final name.

This module has no Qt imports and can be reused from a CLI.

File layout (version 2; version 1 files are still readable)
-----------------------------------------------------------
    offset  size  field
    0       4     magic "CBX1"
    4       1     format version (1 or 2)
    5       1     kdf id (1 = scrypt)
    6       1     scrypt log2(N)
    7       1     scrypt r
    8       1     scrypt p
    9       16    salt
    25      8     nonce prefix
    33      4     chunk size (big-endian)
    37      1     kind (0 = file, 1 = folder)        [version 2 only]
    38      1     flags (bit 0 = key file required)  [version 2 only]
    39      ...   chunks: ciphertext (chunk size bytes) + 16-byte tag, last one shorter
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import os
import shutil
import struct
import tarfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import BinaryIO, Callable, Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b"CBX1"
VERSION = 2
SUPPORTED_VERSIONS = (1, 2)
KDF_SCRYPT = 1
SUFFIX = ".cbx"

KIND_FILE = 0
KIND_FOLDER = 1
FLAG_KEYFILE = 1

SALT_SIZE = 16
NONCE_PREFIX_SIZE = 8
TAG_SIZE = 16
KEY_SIZE = 32
DEFAULT_CHUNK_SIZE = 1 << 20  # 1 MiB
MAX_CHUNK_SIZE = 1 << 26  # 64 MiB, bound for values read from untrusted headers
MIN_PASSWORD_LENGTH = 8
MAX_TEXT_BYTES = 16 << 20  # limit for text mode, which works fully in memory
TOKEN_PREFIX = "cbx1:"

# Upper bounds for KDF parameters read from a file header. They stop a crafted file
# from forcing an enormous memory allocation (memory is about 128 * N * r bytes).
MAX_LOG_N = 20
MIN_LOG_N = 10
MAX_R = 8
MAX_P = 4

_HEADER_V1 = struct.Struct(">4sBBBBB16s8sI")
_HEADER_V2 = struct.Struct(">4sBBBBB16s8sIBB")
HEADER_SIZE_V1 = _HEADER_V1.size
HEADER_SIZE = _HEADER_V2.size

ProgressFn = Callable[[float, str], None]
CheckFn = Callable[[], None]
WarnFn = Callable[[str], None]


class CryptoError(Exception):
    """Base class. The message is safe to show to the user."""


class WeakPasswordError(CryptoError):
    pass


class InvalidFormatError(CryptoError):
    pass


class AuthenticationError(CryptoError):
    pass


class FileAccessError(CryptoError):
    pass


class KeyFileError(CryptoError):
    pass


# Names of exceptions whose text is written for the user (used to strip "TypeName: ").
USER_ERROR_NAMES = (
    "CryptoError",
    "WeakPasswordError",
    "InvalidFormatError",
    "AuthenticationError",
    "FileAccessError",
    "KeyFileError",
)


@dataclass(frozen=True)
class KdfParams:
    """scrypt cost parameters. Defaults use about 128 MiB of memory."""

    log_n: int = 17
    r: int = 8
    p: int = 1


@dataclass(frozen=True)
class Header:
    kdf: KdfParams
    salt: bytes
    nonce_prefix: bytes
    chunk_size: int
    kind: int
    flags: int
    raw: bytes

    @property
    def needs_keyfile(self) -> bool:
        return bool(self.flags & FLAG_KEYFILE)

    @property
    def size(self) -> int:
        return len(self.raw)


# --------------------------------------------------------------------------- keys


def normalize_password(password: str) -> bytes:
    """NFC-normalize so the same visible password works across platforms."""
    return unicodedata.normalize("NFC", password).encode("utf-8")


def validate_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise WeakPasswordError(f"Use at least {MIN_PASSWORD_LENGTH} characters.")


def keyfile_digest(path: Path) -> bytes:
    """SHA-256 of the key file contents, read in blocks."""
    digest = hashlib.sha256()
    total = 0
    try:
        with open(path, "rb") as handle:
            while True:
                block = handle.read(1 << 20)
                if not block:
                    break
                total += len(block)
                digest.update(block)
    except OSError as exc:
        raise FileAccessError(f"Cannot read the key file: {exc.strerror or exc}") from exc
    if total == 0:
        raise KeyFileError("The key file is empty.")
    return digest.digest()


def derive_key(
    password: str, salt: bytes, params: KdfParams, keyfile_hash: Optional[bytes] = None
) -> bytes:
    material = normalize_password(password)
    if keyfile_hash is not None:
        material = len(material).to_bytes(4, "big") + material + keyfile_hash
    kdf = Scrypt(salt=salt, length=KEY_SIZE, n=1 << params.log_n, r=params.r, p=params.p)
    return kdf.derive(material)


# ------------------------------------------------------------------------- header


def build_header(
    params: KdfParams,
    salt: bytes,
    nonce_prefix: bytes,
    chunk_size: int,
    kind: int = KIND_FILE,
    flags: int = 0,
) -> bytes:
    return _HEADER_V2.pack(
        MAGIC, VERSION, KDF_SCRYPT, params.log_n, params.r, params.p,
        salt, nonce_prefix, chunk_size, kind, flags,
    )


def parse_header(raw: bytes) -> Header:
    if len(raw) < len(MAGIC) or raw[: len(MAGIC)] != MAGIC:
        raise InvalidFormatError("This is not a CipherBox file.")
    if len(raw) < 5:
        raise InvalidFormatError("The file is too short to be a CipherBox file.")
    version = raw[4]
    if version not in SUPPORTED_VERSIONS:
        raise InvalidFormatError(f"Unsupported file version: {version}.")
    needed = HEADER_SIZE_V1 if version == 1 else HEADER_SIZE
    if len(raw) < needed:
        raise InvalidFormatError("The file is too short to be a CipherBox file.")
    if version == 1:
        _, _, kdf_id, log_n, r, p, salt, prefix, chunk_size = _HEADER_V1.unpack(raw[:needed])
        kind, flags = KIND_FILE, 0
    else:
        _, _, kdf_id, log_n, r, p, salt, prefix, chunk_size, kind, flags = _HEADER_V2.unpack(
            raw[:needed]
        )
    if kdf_id != KDF_SCRYPT:
        raise InvalidFormatError("Unsupported key derivation method.")
    if not (MIN_LOG_N <= log_n <= MAX_LOG_N and 1 <= r <= MAX_R and 1 <= p <= MAX_P):
        raise InvalidFormatError("The file header contains invalid key derivation settings.")
    if not (1 <= chunk_size <= MAX_CHUNK_SIZE):
        raise InvalidFormatError("The file header contains an invalid chunk size.")
    if kind not in (KIND_FILE, KIND_FOLDER) or flags & ~FLAG_KEYFILE:
        raise InvalidFormatError("The file header contains unsupported options.")
    return Header(KdfParams(log_n, r, p), salt, prefix, chunk_size, kind, flags, raw[:needed])


def read_header(handle: BinaryIO) -> Header:
    raw = _read_exact(handle, HEADER_SIZE_V1)
    if len(raw) >= 5 and raw[: len(MAGIC)] == MAGIC and raw[4] == 2:
        raw += _read_exact(handle, HEADER_SIZE - HEADER_SIZE_V1)
    return parse_header(raw)


def inspect(path: Path) -> Optional[Header]:
    """Read and validate the header only (no key derivation). None if it is not valid."""
    try:
        with open(path, "rb") as handle:
            return read_header(handle)
    except (OSError, CryptoError):
        return None


def is_cipherbox_file(path: Path) -> bool:
    """Cheap check of the magic bytes; reads 4 bytes."""
    try:
        with open(path, "rb") as handle:
            return handle.read(len(MAGIC)) == MAGIC
    except OSError:
        return False


def default_output_path(source: Path, encrypt: bool) -> Path:
    if encrypt:
        return source.with_name(source.name + SUFFIX)
    if source.suffix.lower() == SUFFIX:
        return source.with_suffix("")
    return source.with_name(source.name + ".decrypted")


# ------------------------------------------------------------------ stream pieces


def _nonce(prefix: bytes, index: int) -> bytes:
    if index >= 1 << 32:
        raise CryptoError("The data is too large for the chunk counter.")
    return prefix + index.to_bytes(4, "big")


def _aad(header_raw: bytes, final: bool) -> bytes:
    return header_raw + (b"\x01" if final else b"\x00")


def _read_exact(handle: BinaryIO, size: int) -> bytes:
    """Read up to `size` bytes; returns fewer only at end of file."""
    parts = []
    remaining = size
    while remaining:
        block = handle.read(remaining)
        if not block:
            break
        parts.append(block)
        remaining -= len(block)
    return b"".join(parts)


class _Sealer:
    """Write-only file-like object: write() plaintext, close() seals the final chunk.

    A chunk is emitted only when strictly more than one chunk is buffered, so the last
    chunk is always known to be last (it is empty only when the whole input is empty).
    """

    def __init__(self, out: BinaryIO, aead: AESGCM, header_raw: bytes, prefix: bytes,
                 chunk_size: int, check: CheckFn):
        self._out = out
        self._aead = aead
        self._header = header_raw
        self._prefix = prefix
        self._chunk = chunk_size
        self._check = check
        self._buf = bytearray()
        self._index = 0
        self._closed = False
        self.bytes_in = 0

    def write(self, data) -> int:
        count = len(data)
        self.bytes_in += count
        self._buf += data
        while len(self._buf) > self._chunk:
            self._emit(bytes(self._buf[: self._chunk]), final=False)
            del self._buf[: self._chunk]
        return count

    def flush(self) -> None:
        return None

    def close(self) -> None:
        if self._closed:
            return
        self._emit(bytes(self._buf), final=True)
        self._buf.clear()
        self._closed = True

    def _emit(self, plain: bytes, final: bool) -> None:
        self._check()
        sealed = self._aead.encrypt(_nonce(self._prefix, self._index), plain, _aad(self._header, final))
        self._out.write(sealed)
        self._index += 1


class _Opener:
    """Read-only file-like object that yields verified plaintext chunk by chunk.

    Data is returned only after its own chunk has been authenticated. Call finish()
    so that the remaining chunks (and therefore truncation) are verified as well.
    """

    def __init__(self, source: BinaryIO, aead: AESGCM, header: Header, payload_size: int,
                 check: CheckFn):
        self._source = source
        self._aead = aead
        self._header = header
        self._check = check
        self._block = header.chunk_size + TAG_SIZE
        self._total = max(payload_size, 1)
        self._consumed = 0
        self._index = 0
        self._done = False
        self._buf = b""
        self._pos = 0
        self._current = _read_exact(source, self._block)
        if len(self._current) < TAG_SIZE:
            raise InvalidFormatError("The file is truncated.")

    @property
    def fraction(self) -> float:
        return min(self._consumed / self._total, 1.0)

    def _advance(self) -> bytes:
        self._check()
        following = _read_exact(self._source, self._block)
        final = not following
        try:
            plain = self._aead.decrypt(
                _nonce(self._header.nonce_prefix, self._index),
                self._current,
                _aad(self._header.raw, final),
            )
        except InvalidTag:
            if self._index == 0:
                who = "password or key file" if self._header.needs_keyfile else "password"
                raise AuthenticationError(f"Wrong {who}, or the file is corrupted.") from None
            raise AuthenticationError(
                "The file is corrupted, truncated or has been modified."
            ) from None
        self._consumed += len(self._current)
        self._current = following
        self._index += 1
        self._done = final
        return plain

    def read(self, size: Optional[int] = -1) -> bytes:
        if size is None or size < 0:
            parts = [self._buf[self._pos:]]
            self._buf, self._pos = b"", 0
            while not self._done:
                parts.append(self._advance())
            return b"".join(parts)
        while len(self._buf) - self._pos < size and not self._done:
            self._buf = self._buf[self._pos:] + self._advance()
            self._pos = 0
        out = self._buf[self._pos : self._pos + size]
        self._pos += len(out)
        return out

    def finish(self) -> None:
        while not self._done:
            self._advance()


# -------------------------------------------------------------------- path checks


def _noop_progress(fraction: float, message: str) -> None:
    return None


def _noop_check() -> None:
    return None


def _os_message(exc: OSError) -> str:
    text = f"File error: {exc.strerror or exc}"
    if exc.filename:
        text += f" ({Path(str(exc.filename)).name})"
    return text


def _remove_quietly(path: Path) -> None:
    try:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink()
    except OSError:
        pass


def _check_common(source: Path, dest: Path) -> None:
    if dest.exists():
        try:
            if dest.samefile(source):
                raise FileAccessError("The output must differ from the input file.")
        except OSError:
            pass
    if not dest.parent.is_dir():
        raise FileAccessError("The output folder does not exist.")


def _check_file_dest(dest: Path, overwrite: bool) -> None:
    if dest.exists():
        if not overwrite:
            raise FileAccessError(f"{dest.name} already exists.")
        if dest.is_dir():
            raise FileAccessError("The output path is a directory.")


def _temp_for(dest: Path, must_not_exist: bool) -> Path:
    tmp = dest.with_name(dest.name + ".part")
    if tmp.is_dir() or (must_not_exist and tmp.exists()):
        raise FileAccessError(f"{tmp.name} already exists. Remove it and try again.")
    return tmp


# ----------------------------------------------------------------------- encrypt


def _encrypt_stream(
    out: BinaryIO,
    feed: Callable[[_Sealer], None],
    password: str,
    keyfile_hash: Optional[bytes],
    kind: int,
    params: KdfParams,
    chunk_size: int,
    progress: ProgressFn,
    check: CheckFn,
) -> tuple[AESGCM, bytes]:
    flags = FLAG_KEYFILE if keyfile_hash is not None else 0
    salt = os.urandom(SALT_SIZE)
    prefix = os.urandom(NONCE_PREFIX_SIZE)
    header_raw = build_header(params, salt, prefix, chunk_size, kind, flags)
    progress(0.0, "Deriving key")
    aead = AESGCM(derive_key(password, salt, params, keyfile_hash))
    check()
    out.write(header_raw)
    sealer = _Sealer(out, aead, header_raw, prefix, chunk_size, check)
    feed(sealer)
    sealer.close()
    return aead, header_raw


def _scan_folder(root: Path, warn: Optional[WarnFn]) -> tuple[list[tuple[Path, str, bool]], int]:
    """List (path, archive name, is_dir) in a stable order, and the total file bytes."""
    entries: list[tuple[Path, str, bool]] = []
    total = 0
    skipped = 0
    for base, dirnames, filenames in os.walk(root, followlinks=False):
        base_path = Path(base)
        keep = []
        for name in sorted(dirnames):
            path = base_path / name
            if path.is_symlink():
                skipped += 1
                continue
            keep.append(name)
            entries.append((path, path.relative_to(root).as_posix(), True))
        dirnames[:] = keep
        for name in sorted(filenames):
            path = base_path / name
            if path.is_symlink() or not path.is_file():
                skipped += 1
                continue
            entries.append((path, path.relative_to(root).as_posix(), False))
            total += path.stat().st_size
    if skipped and warn is not None:
        warn(f"Skipped {skipped} symbolic link(s) or special file(s).")
    return entries, total


def encrypt_path(
    source: Path,
    dest: Path,
    password: str,
    *,
    keyfile: Optional[Path] = None,
    overwrite: bool = False,
    params: KdfParams = KdfParams(),
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    verify: bool = False,
    progress: Optional[ProgressFn] = None,
    check: Optional[CheckFn] = None,
    warn: Optional[WarnFn] = None,
) -> Path:
    """Encrypt a file or a folder into `dest`. `check` may raise to cancel; cleanup is automatic.

    With `verify=True` the written file is read back and every chunk is authenticated
    before it is renamed to `dest`, so a bad write never appears under the final name.
    The read-back may be served from the operating system cache, so it detects errors in
    this program and in the write path, not necessarily faults on the physical disk.
    """
    source, dest = Path(source), Path(dest)
    validate_password(password)
    if not (1 <= chunk_size <= MAX_CHUNK_SIZE):
        raise ValueError("chunk_size out of range")
    progress = progress or _noop_progress
    check = check or _noop_check

    is_folder = source.is_dir()
    if not (is_folder or source.is_file()):
        raise FileAccessError("The selected source does not exist.")
    _check_common(source, dest)
    _check_file_dest(dest, overwrite)
    if is_folder:
        src_real, dest_real = source.resolve(), dest.resolve()
        if dest_real == src_real or src_real in dest_real.parents:
            raise FileAccessError("The output must be outside the folder being encrypted.")
    tmp = _temp_for(dest, must_not_exist=False)
    key_hash = keyfile_digest(Path(keyfile)) if keyfile is not None else None

    def feed(sealer: _Sealer) -> None:
        if is_folder:
            _seal_folder(source, sealer, progress, check, warn)
        else:
            _seal_file(source, sealer, progress)

    created = False
    try:
        created = True
        with open(tmp, "wb") as out:
            aead, header_raw = _encrypt_stream(
                out, feed, password, key_hash,
                KIND_FOLDER if is_folder else KIND_FILE, params, chunk_size, progress, check,
            )
            out.flush()
            os.fsync(out.fileno())
        if verify:
            _verify_written(tmp, aead, header_raw, progress, check)
        else:
            progress(1.0, "Encrypting")
        os.replace(tmp, dest)
    except BaseException as exc:
        if created:
            _remove_quietly(tmp)
        if isinstance(exc, OSError):
            raise FileAccessError(_os_message(exc)) from exc
        raise
    return dest


def _verify_written(
    path: Path, aead: AESGCM, header_raw: bytes, progress: ProgressFn, check: CheckFn
) -> None:
    """Read the freshly written file back and authenticate every chunk."""
    header = parse_header(header_raw)
    with open(path, "rb") as handle:
        handle.seek(header.size)
        opener = _Opener(handle, aead, header, path.stat().st_size - header.size, check)
        try:
            while opener.read(1 << 20):
                progress(opener.fraction, "Verifying")
            opener.finish()
        except AuthenticationError:
            raise AuthenticationError(
                "Verification failed: the encrypted file could not be read back correctly."
            ) from None
    progress(1.0, "Verifying")


def _seal_file(source: Path, sealer: _Sealer, progress: ProgressFn) -> None:
    total = source.stat().st_size
    with open(source, "rb") as handle:
        while True:
            block = handle.read(1 << 20)
            if not block:
                break
            sealer.write(block)
            progress(min(sealer.bytes_in / total, 1.0) if total else 1.0, "Encrypting")


def _seal_folder(
    root: Path, sealer: _Sealer, progress: ProgressFn, check: CheckFn, warn: Optional[WarnFn]
) -> None:
    entries, total = _scan_folder(root, warn)
    estimate = max(total + 1024 * len(entries) + 10240, 1)
    with tarfile.open(fileobj=sealer, mode="w|", format=tarfile.PAX_FORMAT) as tar:
        for path, arcname, is_dir in entries:
            check()
            info = tar.gettarinfo(str(path), arcname)
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.mode &= 0o777
            if is_dir:
                tar.addfile(info)
            else:
                with open(path, "rb") as handle:
                    tar.addfile(info, handle)
            progress(min(sealer.bytes_in / estimate, 0.99), "Encrypting")


# ----------------------------------------------------------------------- decrypt


def _key_hash_for(header: Header, keyfile: Optional[Path]) -> Optional[bytes]:
    if header.needs_keyfile:
        if keyfile is None:
            raise KeyFileError("This file requires a key file.")
        return keyfile_digest(Path(keyfile))
    if keyfile is not None:
        raise KeyFileError("This file was not encrypted with a key file.")
    return None


def _open_stream(
    source: BinaryIO,
    size: int,
    password: str,
    keyfile: Optional[Path],
    progress: ProgressFn,
    check: CheckFn,
    precheck: Optional[Callable[[Header], None]] = None,
) -> tuple[Header, _Opener]:
    header = read_header(source)
    if precheck is not None:
        precheck(header)
    key_hash = _key_hash_for(header, keyfile)
    progress(0.0, "Deriving key")
    aead = AESGCM(derive_key(password, header.salt, header.kdf, key_hash))
    check()
    return header, _Opener(source, aead, header, size - header.size, check)


def decrypt_path(
    source: Path,
    dest: Path,
    password: str,
    *,
    keyfile: Optional[Path] = None,
    overwrite: bool = False,
    progress: Optional[ProgressFn] = None,
    check: Optional[CheckFn] = None,
) -> Path:
    """Decrypt `source` into `dest` (a file, or a new folder for an encrypted folder).

    Nothing is left under `dest` unless every chunk verifies. An existing folder is
    never overwritten.
    """
    source, dest = Path(source), Path(dest)
    if not password:
        raise WeakPasswordError("Enter the password.")
    progress = progress or _noop_progress
    check = check or _noop_check
    if not source.is_file():
        raise FileAccessError("The selected source is not a file.")
    _check_common(source, dest)

    tmp = dest.with_name(dest.name + ".part")
    created = False

    def precheck(header: Header) -> None:
        if header.kind == KIND_FOLDER:
            if dest.exists():
                raise FileAccessError(f"{dest.name} already exists. Choose another output.")
            _temp_for(dest, must_not_exist=True)
        else:
            _check_file_dest(dest, overwrite)
            _temp_for(dest, must_not_exist=False)

    try:
        with open(source, "rb") as handle:
            header, opener = _open_stream(
                handle, source.stat().st_size, password, keyfile, progress, check, precheck
            )
            created = True
            if header.kind == KIND_FOLDER:
                _extract_folder(opener, tmp, progress)
            else:
                with open(tmp, "wb") as out:
                    while True:
                        data = opener.read(1 << 20)
                        if not data:
                            break
                        out.write(data)
                        progress(opener.fraction, "Decrypting")
                    out.flush()
                    os.fsync(out.fileno())
            opener.finish()
        progress(1.0, "Decrypting")
        os.replace(tmp, dest)
    except BaseException as exc:
        if created:
            _remove_quietly(tmp)
        if isinstance(exc, OSError):
            raise FileAccessError(_os_message(exc)) from exc
        raise
    return dest


def _safe_target(root: Path, name: str) -> Path:
    """Map an archive entry name to a path inside `root`, or raise."""
    posix = PurePosixPath(name)
    bad = posix.is_absolute() or ".." in posix.parts or "\x00" in name
    if os.name == "nt":
        bad = bad or bool(PureWindowsPath(name).drive) or "\\" in name
    if bad:
        raise InvalidFormatError("The archive contains an unsafe path.")
    target = (root / posix).resolve()
    if target != root and root not in target.parents:
        raise InvalidFormatError("The archive contains an unsafe path.")
    return target


def _extract_folder(opener: _Opener, tmp_dir: Path, progress: ProgressFn) -> None:
    tmp_dir.mkdir()
    root = tmp_dir.resolve()
    try:
        with tarfile.open(fileobj=opener, mode="r|") as tar:
            for member in tar:
                target = _safe_target(root, member.name)
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                elif member.isreg():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    stream = tar.extractfile(member)
                    with open(target, "wb") as out:
                        shutil.copyfileobj(stream, out, 1 << 20)
                    try:
                        os.chmod(target, (member.mode & 0o777) | 0o600)
                        os.utime(target, (member.mtime, member.mtime))
                    except OSError:
                        pass
                else:
                    raise InvalidFormatError("The archive contains an unsupported entry.")
                progress(min(opener.fraction, 0.99), "Decrypting")
    except tarfile.TarError as exc:
        raise InvalidFormatError("The archive inside the file is damaged.") from exc


# ------------------------------------------------------------------- bytes / text


def encrypt_bytes(
    data: bytes,
    password: str,
    *,
    keyfile: Optional[Path] = None,
    params: KdfParams = KdfParams(),
    progress: Optional[ProgressFn] = None,
    check: Optional[CheckFn] = None,
) -> bytes:
    validate_password(password)
    if len(data) > MAX_TEXT_BYTES:
        raise CryptoError("The text is too large. Use file mode for large data.")
    progress = progress or _noop_progress
    check = check or _noop_check
    key_hash = keyfile_digest(Path(keyfile)) if keyfile is not None else None
    out = io.BytesIO()
    _encrypt_stream(out, lambda sealer: sealer.write(data), password, key_hash,
                    KIND_FILE, params, DEFAULT_CHUNK_SIZE, progress, check)
    progress(1.0, "Encrypting")
    return out.getvalue()


def decrypt_bytes(
    blob: bytes,
    password: str,
    *,
    keyfile: Optional[Path] = None,
    progress: Optional[ProgressFn] = None,
    check: Optional[CheckFn] = None,
) -> bytes:
    if not password:
        raise WeakPasswordError("Enter the password.")
    if len(blob) > MAX_TEXT_BYTES + 4096:
        raise CryptoError("The data is too large for text mode.")
    progress = progress or _noop_progress
    check = check or _noop_check

    def precheck(header: Header) -> None:
        if header.kind != KIND_FILE:
            raise InvalidFormatError("This is an encrypted folder, not text.")

    header, opener = _open_stream(
        io.BytesIO(blob), len(blob), password, keyfile, progress, check, precheck
    )
    data = opener.read()
    opener.finish()
    progress(1.0, "Decrypting")
    return data


def encode_token(blob: bytes) -> str:
    return TOKEN_PREFIX + base64.urlsafe_b64encode(blob).decode("ascii").rstrip("=")


def decode_token(token: str) -> bytes:
    cleaned = "".join(token.split())
    if not cleaned.startswith(TOKEN_PREFIX):
        raise InvalidFormatError("This is not a CipherBox token.")
    body = cleaned[len(TOKEN_PREFIX):]
    try:
        return base64.b64decode(body + "=" * (-len(body) % 4), altchars=b"-_", validate=True)
    except (ValueError, binascii.Error):
        raise InvalidFormatError("The token is damaged.") from None


def encrypt_text(text: str, password: str, **kwargs) -> str:
    """Encrypt text into a portable token that starts with 'cbx1:'."""
    return encode_token(encrypt_bytes(text.encode("utf-8"), password, **kwargs))


def decrypt_text(token: str, password: str, **kwargs) -> str:
    plain = decrypt_bytes(decode_token(token), password, **kwargs)
    try:
        return plain.decode("utf-8")
    except UnicodeDecodeError:
        raise InvalidFormatError("The decrypted data is not valid text.") from None


# Names kept from version 1 of this module.
encrypt_file = encrypt_path
decrypt_file = decrypt_path
