"""Pure-Python event hub for core/. No Qt imports. Copy to <package>/core/events.py."""

from __future__ import annotations

import logging
import threading
from typing import Callable

log = logging.getLogger(__name__)


class EventHub:
    """Named events, thread-safe. Subscribers must be fast and must not raise."""

    def __init__(self) -> None:
        self._subs: dict[str, list[Callable]] = {}
        self._lock = threading.RLock()

    def subscribe(self, name: str, callback: Callable) -> Callable[[], None]:
        """Register callback; returns a function that removes it."""
        with self._lock:
            self._subs.setdefault(name, []).append(callback)

        def unsubscribe() -> None:
            with self._lock:
                if callback in self._subs.get(name, []):
                    self._subs[name].remove(callback)

        return unsubscribe

    def emit(self, name: str, *args) -> None:
        with self._lock:
            targets = list(self._subs.get(name, ()))
        for callback in targets:
            try:
                callback(*args)
            except Exception:  # noqa: BLE001 - one bad subscriber must not break the engine
                log.exception("event subscriber failed: %s", name)
