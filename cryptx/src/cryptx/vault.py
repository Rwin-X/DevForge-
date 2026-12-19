"""Encrypted key vault.

All saved keys live in one file (default ``~/.cryptx/vault.cryx``) that is
encrypted as a whole with AES-256-GCM under a key derived from a master
password via scrypt. Key names and metadata are encrypted too.
"""
from __future__ import annotations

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

from . import core
from .core import CryptxError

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
    def open(cls, path: Path, password: bytes, n_log2: int = core.SCRYPT_N_LOG2) -> "Vault":
        """Unlock an existing vault, or start a new (unsaved) one."""
        if not path.exists():
            salt = os.urandom(core.SALT_LEN)
            key = core.derive_password_key(password, salt, n_log2, core.SCRYPT_R, core.SCRYPT_P)
            return cls(path, key, salt, n_log2, {})

        blob = path.read_bytes()
        hdr_len = 4 + 1 + 3 + core.SALT_LEN + 12
        if len(blob) < hdr_len + core.TAG_LEN or blob[:4] != VAULT_MAGIC:
            raise CryptxError(f"{path} is not a cryptx vault")
        if blob[4] != VAULT_VERSION:
            raise CryptxError("unsupported vault version")
        n_log2, r, p = struct.unpack(">BBB", blob[5:8])
        if not (10 <= n_log2 <= 20 and 1 <= r <= 16 and 1 <= p <= 4):
            raise CryptxError("invalid scrypt parameters in vault")
        salt = blob[8:8 + core.SALT_LEN]
        nonce = blob[8 + core.SALT_LEN:hdr_len]
        aad = blob[:8 + core.SALT_LEN]
        key = core.derive_password_key(password, salt, n_log2, r, p)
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
                                         core.SCRYPT_R, core.SCRYPT_P) + self._salt)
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
        self._salt = os.urandom(core.SALT_LEN)
        self._key = core.derive_password_key(
            new_password, self._salt, self._n_log2, core.SCRYPT_R, core.SCRYPT_P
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
