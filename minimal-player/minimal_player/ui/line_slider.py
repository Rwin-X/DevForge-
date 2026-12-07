"""Thin horizontal slider drawn in theme colors (seek bar, volume)."""
from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QWidget

from . import theme


class LineSlider(QWidget):
    """Value in 0..1. `moved` fires only for user input, never for set_value()."""

    moved = pyqtSignal(float)
    pressed = pyqtSignal()
    released = pyqtSignal()

    def __init__(self, parent: QWidget | None = None, *, track: int = 3) -> None:
        super().__init__(parent)
        self._value = 0.0
        self._track = track
        self._hover = False
        self._dragging = False
        self.setFixedHeight(20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def value(self) -> float:
        return self._value

    def is_dragging(self) -> bool:
        return self._dragging

    def set_value(self, value: float) -> None:
        value = min(1.0, max(0.0, float(value)))
        if value != self._value:
            self._value = value
            self.update()

    def _value_at(self, x: float) -> float:
        usable = max(1, self.width() - 1)
        return min(1.0, max(0.0, x / usable))

    def _user_set(self, x: float) -> None:
        self._value = self._value_at(x)
        self.update()
        self.moved.emit(self._value)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self._dragging = True
            self.pressed.emit()
            self._user_set(event.position().x())

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._dragging:
            self._user_set(event.position().x())

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._dragging and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self.released.emit()
            self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        t = float(self._track + (1 if self._hover or self._dragging else 0))
        y = (h - t) / 2
        radius = t / 2
        base = QColor(theme.BORDER)
        fill = QColor(theme.ACCENT if self.isEnabled() else theme.TEXT_TERTIARY)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(base)
        painter.drawRoundedRect(QRectF(0, y, w, t), radius, radius)
        fill_w = self._value * w
        if fill_w > 0:
            painter.setBrush(fill)
            painter.drawRoundedRect(QRectF(0, y, max(fill_w, t), t), radius, radius)
        if (self._hover or self._dragging) and self.isEnabled():
            r = 5.0
            cx = min(max(fill_w, r), w - r)
            painter.setBrush(QColor(theme.TEXT_PRIMARY))
            painter.drawEllipse(QRectF(cx - r, h / 2 - r, r * 2, r * 2))
