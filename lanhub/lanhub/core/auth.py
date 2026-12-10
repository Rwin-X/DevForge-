"""PIN hashing, login throttling and browser sessions. No Qt imports."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time

_N, _R, _P = 2 ** 14, 8, 1


def hash_pin(pin: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(pin.encode(), salt=salt, n=_N, r=_R, p=_P,
                            dklen=32, maxmem=2 ** 26)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_pin(pin: str, stored: str) -> bool:
    try:
        algo, salt_hex, digest_hex = stored.split("$")
        if algo != "scrypt":
            return False
        expected = bytes.fromhex(digest_hex)
        candidate = hashlib.scrypt(pin.encode(), salt=bytes.fromhex(salt_hex),
                                   n=_N, r=_R, p=_P, dklen=len(expected), maxmem=2 ** 26)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(candidate, expected)


class LoginGuard:
    """Per-client lockout after repeated wrong PINs."""
    MAX_FAILS = 5
    LOCK_SECONDS = 60.0

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state: dict[str, list[float]] = {}   # ip -> [fails, locked_until]

    def locked_for(self, ip: str) -> float:
        with self._lock:
            entry = self._state.get(ip)
            return max(0.0, entry[1] - time.time()) if entry else 0.0

    def failed(self, ip: str) -> bool:
        """Register a failure. Returns True when the client is now locked out."""
        with self._lock:
            if len(self._state) > 1024:
                now = time.time()
                self._state = {k: v for k, v in self._state.items() if v[1] > now}
            entry = self._state.setdefault(ip, [0.0, 0.0])
            entry[0] += 1
            if entry[0] >= self.MAX_FAILS:
                entry[0] = 0
                entry[1] = time.time() + self.LOCK_SECONDS
                return True
            return False

    def succeeded(self, ip: str) -> None:
        with self._lock:
            self._state.pop(ip, None)


class Sessions:
    TTL = 12 * 3600.0
    MAX = 256

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tokens: dict[str, float] = {}

    def create(self) -> str:
        token = secrets.token_urlsafe(32)
        now = time.time()
        with self._lock:
            self._tokens = {t: e for t, e in self._tokens.items() if e > now}
            while len(self._tokens) >= self.MAX:
                self._tokens.pop(next(iter(self._tokens)))
            self._tokens[token] = now + self.TTL
        return token

    def valid(self, token: str) -> bool:
        if not token:
            return False
        with self._lock:
            expires = self._tokens.get(token)
            return bool(expires and expires > time.time())

    def revoke(self, token: str) -> None:
        with self._lock:
            self._tokens.pop(token, None)

    def clear(self) -> None:
        with self._lock:
            self._tokens.clear()
