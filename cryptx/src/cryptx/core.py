"""cryptx core: a streaming, authenticated encryption container.

File layout (all integers big-endian)::

    magic        4   b"CRYX"
    version      1   1
    cipher       1   1 = AES-256-GCM, 2 = ChaCha20-Poly1305
    mode         1   0 = raw key, 1 = password (scrypt), 2 = RSA-OAEP hybrid
    chunk_log2   1   plaintext chunk size = 2**chunk_log2 (default 1 MiB)
    nonce_prefix 8   random per file
    mode 0:  salt(16)                       -> file key = HKDF-SHA256(key, salt)
    mode 1:  log2(N) r p (1 byte each), salt(16)   -> file key = scrypt(password)
    mode 2:  u16 length + RSA-OAEP(SHA-256) wrapped random 32-byte file key
    body         N chunks, each ciphertext || 16-byte tag

Every chunk uses nonce = nonce_prefix || u32 counter and authenticates the
whole header plus a "final chunk" flag as associated data. That makes
reordering, truncation, extension and header tampering all detectable
(STREAM construction), while memory use stays at ~2 chunks for any file size.
"""
from __future__ import annotations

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
