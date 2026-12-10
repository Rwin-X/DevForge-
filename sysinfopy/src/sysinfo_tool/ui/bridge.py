"""Qt side of the core event hub. core/ stays free of Qt; this turns its events into signals."""

from __future__ import annotations

from functools import partial
from typing import Callable, Iterable

from PyQt6.QtCore import QObject, pyqtSignal


class QtBridge(QObject):
    """Subscribe to named events of a core EventHub and re-emit them as one Qt signal.
    Safe to trigger from any thread: Qt queues delivery to receivers on the UI thread."""

    event = pyqtSignal(str, object)  # (name, args tuple)

    def __init__(self, hub, names: Iterable[str], parent: QObject | None = None):
        super().__init__(parent)
        self._slots: dict[str, list[Callable]] = {}
        self._unsubscribe = [hub.subscribe(name, partial(self._forward, name)) for name in names]
        self.event.connect(self._dispatch)  # one bound-method connection, no lambdas

    def _forward(self, name: str, *args) -> None:
        self.event.emit(name, args)

    def on(self, name: str, slot: Callable) -> None:
        """Call slot(*args) on the UI thread whenever `name` fires."""
        self._slots.setdefault(name, []).append(slot)

    def _dispatch(self, name: str, args: tuple) -> None:
        for slot in list(self._slots.get(name, ())):
            slot(*args)

    def close(self) -> None:
        for undo in self._unsubscribe:
            undo()
        self._unsubscribe.clear()
