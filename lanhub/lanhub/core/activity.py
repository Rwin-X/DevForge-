"""Thread-safe activity log and transfer counters. No Qt imports."""
from __future__ import annotations

import logging
import threading
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Callable, Iterator

log = logging.getLogger(__name__)

KINDS = ("start", "stop", "upload", "download", "delete",
         "login_ok", "login_fail", "aborted", "error")


@dataclass(frozen=True)
class Event:
    ts: float
    kind: str
    client: str
    name: str = ""
    size: int = 0
    detail: str = ""


@dataclass(frozen=True)
class Stats:
    uploads: int
    downloads: int
    bytes_up: int
    bytes_down: int
    active: int
    clients: int


class Activity:
    CLIENT_WINDOW = 120.0

    def __init__(self, capacity: int = 500):
        self._lock = threading.Lock()
        self._events: deque[Event] = deque(maxlen=capacity)
        self._listeners: list[Callable[[Event], None]] = []
        self._seen: dict[str, float] = {}
        self._uploads = self._downloads = 0
        self._bytes_up = self._bytes_down = 0
        self._active = 0

    def subscribe(self, callback: Callable[[Event], None]) -> Callable[[], None]:
        with self._lock:
            self._listeners.append(callback)

        def unsubscribe() -> None:
            with self._lock:
                if callback in self._listeners:
                    self._listeners.remove(callback)
        return unsubscribe

    def record(self, kind: str, client: str = "", name: str = "",
               size: int = 0, detail: str = "") -> Event:
        event = Event(time.time(), kind, client, name, size, detail)
        with self._lock:
            self._events.append(event)
            if kind == "upload":
                self._uploads += 1
            elif kind == "download":
                self._downloads += 1
            listeners = list(self._listeners)
        for callback in listeners:
            try:
                callback(event)
            except Exception:
                log.exception("activity listener failed")
        return event

    def touch(self, client: str) -> None:
        if not client:
            return
        with self._lock:
            self._seen[client] = time.time()
            if len(self._seen) > 512:
                cutoff = time.time() - self.CLIENT_WINDOW
                self._seen = {c: t for c, t in self._seen.items() if t >= cutoff}

    def add_bytes(self, direction: str, n: int) -> None:
        with self._lock:
            if direction == "up":
                self._bytes_up += n
            else:
                self._bytes_down += n

    @contextmanager
    def transfer(self) -> Iterator[None]:
        with self._lock:
            self._active += 1
        try:
            yield
        finally:
            with self._lock:
                self._active -= 1

    def recent(self) -> list[Event]:
        with self._lock:
            return list(self._events)

    def stats(self) -> Stats:
        cutoff = time.time() - self.CLIENT_WINDOW
        with self._lock:
            clients = sum(1 for t in self._seen.values() if t >= cutoff)
            return Stats(self._uploads, self._downloads, self._bytes_up,
                         self._bytes_down, self._active, clients)
