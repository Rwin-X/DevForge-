"""Frameless window chrome: title bar and procedurally drawn control glyphs."""
from __future__ import annotations

from PyQt6.QtCore import QPoint, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QMainWindow, QPushButton, QWidget

from . import style


class WindowControlButton(QPushButton):
    """Minimize / maximize / restore / close glyph drawn with QPainter."""

    def __init__(self, glyph: str) -> None:
        super().__init__()
        self._glyph = glyph
        self.setFixedSize(28, 28)
        self.setFlat(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def set_glyph(self, glyph: str) -> None:
        self._glyph = glyph
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        hover = self.underMouse()
        if hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(style.BG_HOVER))
            painter.drawRoundedRect(QRectF(self.rect()), 6, 6)
        if self._glyph == "close":
            color = QColor("#e07a70" if hover else style.DANGER)
        else:
            color = QColor(style.TEXT_PRIMARY if hover else style.TEXT_SECONDARY)
        painter.setPen(color)
        cx, cy, s = self.width() // 2, self.height() // 2, 5
        if self._glyph == "minimize":
            painter.drawLine(cx - s, cy, cx + s, cy)
        elif self._glyph == "maximize":
            painter.drawRect(cx - s, cy - s, 2 * s, 2 * s)
        elif self._glyph == "restore":
            painter.drawRect(cx - s + 2, cy - s, 2 * s - 2, 2 * s - 2)
            painter.drawRect(cx - s, cy - s + 2, 2 * s - 2, 2 * s - 2)
        else:
            painter.drawLine(cx - s, cy - s, cx + s, cy + s)
            painter.drawLine(cx - s, cy + s, cx + s, cy - s)


class TitleBar(QWidget):
    """Slim custom title bar with drag-to-move and double-click maximize."""

    def __init__(self, window: QMainWindow, title: str) -> None:
        super().__init__()
        self._window = window
        self._drag_offset: QPoint | None = None
        self.setObjectName("titleBar")
        self.setFixedHeight(36)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 8, 0)
        layout.setSpacing(2)
        layout.addWidget(QLabel(title))
        layout.addStretch()

        self._max_btn = WindowControlButton("maximize")
        minimize = WindowControlButton("minimize")
        close = WindowControlButton("close")
        minimize.clicked.connect(window.showMinimized)
        self._max_btn.clicked.connect(self._toggle_maximize)
        close.clicked.connect(window.close)
        for btn in (minimize, self._max_btn, close):
            layout.addWidget(btn)

    def _toggle_maximize(self) -> None:
        if self._window.isMaximized():
            self._window.showNormal()
            self._max_btn.set_glyph("maximize")
        else:
            self._window.showMaximized()
            self._max_btn.set_glyph("restore")

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        handle = self._window.windowHandle()
        if handle is not None and handle.startSystemMove():
            return  # native move (also works on Wayland)
        self._drag_offset = event.globalPosition().toPoint() - self._window.pos()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self._window.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None

    def mouseDoubleClickEvent(self, event) -> None:
        self._toggle_maximize()
