"""Generators for key files and passphrases. No Qt imports."""

from __future__ import annotations

import math
import os
import secrets
from functools import lru_cache
from pathlib import Path

from .crypto import CryptoError, FileAccessError

KEYFILE_SIZE = 64
MIN_WORDS = 4
MAX_WORDS = 12
DEFAULT_WORDS = 6
_WORDLIST = Path(__file__).with_name("wordlist.txt")


def create_keyfile(path: Path, size: int = KEYFILE_SIZE) -> Path:
    """Write `size` random bytes to a NEW file. An existing file is never overwritten,
    because replacing a key file would make everything encrypted with it unreadable."""
    path = Path(path)
    if size < 32:
        raise ValueError("A key file needs at least 32 bytes.")
    try:
        with open(path, "xb") as handle:
            handle.write(os.urandom(size))
            handle.flush()
            os.fsync(handle.fileno())
    except FileExistsError:
        raise FileAccessError(f"{path.name} already exists. Choose a new name.") from None
    except OSError as exc:
        raise FileAccessError(f"Cannot create the key file: {exc.strerror or exc}") from exc
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


@lru_cache(maxsize=1)
def wordlist() -> tuple[str, ...]:
    words = tuple(w for w in _WORDLIST.read_text(encoding="utf-8").split() if w)
    if len(words) != 2048 or len(set(words)) != len(words):
        raise CryptoError("The word list is damaged.")
    return words


def passphrase_bits(words: int) -> float:
    """Entropy of a passphrase of `words` words chosen uniformly from the list."""
    return words * math.log2(len(wordlist()))


def generate_passphrase(words: int = DEFAULT_WORDS, separator: str = "-") -> str:
    if not (MIN_WORDS <= words <= MAX_WORDS):
        raise ValueError(f"words must be between {MIN_WORDS} and {MAX_WORDS}")
    pool = wordlist()
    return separator.join(secrets.choice(pool) for _ in range(words))
