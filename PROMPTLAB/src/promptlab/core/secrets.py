"""Credential storage through the operating system credential store (keyring).

API keys are never written to the database, settings files or logs. When no OS credential
store is available the app still runs (Ollama and the mock provider need no key) but refuses
to save keys instead of falling back to plaintext.
"""

from __future__ import annotations

import logging
from typing import Protocol

log = logging.getLogger("promptlab.secrets")

SERVICE_NAME = "promptlab"


class SecretStoreError(RuntimeError):
    """Credential store failure. The message never contains a secret value."""


class SecretStore(Protocol):
    available: bool

    def get(self, ref: str) -> str | None: ...
    def set(self, ref: str, value: str) -> None: ...
    def delete(self, ref: str) -> None: ...


class KeyringSecretStore:
    available = True

    def __init__(self, service: str = SERVICE_NAME) -> None:
        self._service = service

    def get(self, ref: str) -> str | None:
        import keyring
        from keyring.errors import KeyringError

        try:
            return keyring.get_password(self._service, ref)
        except KeyringError as exc:
            raise SecretStoreError(f"Credential store read failed: {type(exc).__name__}") from None

    def set(self, ref: str, value: str) -> None:
        import keyring
        from keyring.errors import KeyringError

        try:
            keyring.set_password(self._service, ref, value)
        except KeyringError as exc:
            raise SecretStoreError(f"Credential store write failed: {type(exc).__name__}") from None

    def delete(self, ref: str) -> None:
        import keyring
        from keyring.errors import KeyringError, PasswordDeleteError

        try:
            keyring.delete_password(self._service, ref)
        except PasswordDeleteError:
            return
        except KeyringError as exc:
            raise SecretStoreError(f"Credential store delete failed: {type(exc).__name__}") from None


class UnavailableSecretStore:
    """Used when the OS offers no credential store. Reads return None; writes are refused."""

    available = False

    def get(self, ref: str) -> str | None:
        return None

    def set(self, ref: str, value: str) -> None:
        raise SecretStoreError("No operating system credential store is available; API keys cannot be saved.")

    def delete(self, ref: str) -> None:
        return None


class MemorySecretStore:
    """In-memory store for tests and demo mode. Never persists."""

    available = True

    def __init__(self) -> None:
        self._data: dict[str, str] = {}

    def get(self, ref: str) -> str | None:
        return self._data.get(ref)

    def set(self, ref: str, value: str) -> None:
        self._data[ref] = value

    def delete(self, ref: str) -> None:
        self._data.pop(ref, None)


def make_secret_store() -> SecretStore:
    """Return the OS-backed store when a usable backend exists, otherwise the refusing store."""
    try:
        import keyring
        from keyring.backends import fail

        backend = keyring.get_keyring()
        if isinstance(backend, fail.Keyring):
            return UnavailableSecretStore()
        children = getattr(backend, "backends", None)
        if children is not None and not any(not isinstance(b, fail.Keyring) for b in children):
            return UnavailableSecretStore()
        return KeyringSecretStore()
    except Exception as exc:  # keyring import or backend discovery failure
        log.warning("Credential store unavailable: %s", type(exc).__name__)
        return UnavailableSecretStore()
