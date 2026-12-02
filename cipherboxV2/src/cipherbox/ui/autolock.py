"""Fires a signal after a period without keyboard or mouse activity."""

from __future__ import annotations

import time

from PyQt6.QtCore import QEvent, QObject, QTimer, pyqtSignal
from PyQt6.QtWidgets import QApplication

_ACTIVITY = {
    QEvent.Type.KeyPress,
    QEvent.Type.MouseButtonPress,
    QEvent.Type.MouseMove,
    QEvent.Type.Wheel,
    QEvent.Type.TouchBegin,
}


class AutoLock(QObject):
    lock_requested = pyqtSignal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._interval_ms = 0
        self._last_reset = 0.0
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.lock_requested)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    @property
    def interval_ms(self) -> int:
        return self._interval_ms

    def set_minutes(self, minutes: int) -> None:
        self.set_timeout_ms(max(minutes, 0) * 60_000)

    def set_timeout_ms(self, ms: int) -> None:
        self._interval_ms = max(ms, 0)
        if self._interval_ms:
            self._timer.start(self._interval_ms)
        else:
            self._timer.stop()

    def restart(self) -> None:
        """Count from now again (used after activity, or to postpone a lock)."""
        self._last_reset = time.monotonic()
        if self._interval_ms:
            self._timer.start(self._interval_ms)

    def eventFilter(self, obj, event) -> bool:
        if self._interval_ms and event.type() in _ACTIVITY:
            # Restarting a timer on every mouse move is wasteful, so limit how often.
            if time.monotonic() - self._last_reset >= min(0.5, self._interval_ms / 4000.0):
                self.restart()
        return False
