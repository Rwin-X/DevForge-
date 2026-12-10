"""QR code tile. Needs the optional `segno` package; degrades to a hint without it."""
from __future__ import annotations

from PyQt6.QtCore import QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QWidget

from . import theme

try:
    import segno
except ImportError:                                  # optional dependency
    segno = None

QUIET = 2


class QrTile(QWidget):
    def __init__(self, size: int = 168, parent=None):
        super().__init__(parent)
        self._size = size
        self._matrix: list[list[int]] = []
        self.setFixedSize(size, size)

    @staticmethod
    def available() -> bool:
        return segno is not None

    def set_text(self, text: str) -> None:
        if segno is None or not text:
            self._matrix = []
        else:
            code = segno.make(text, error="m", micro=False)
            self._matrix = [list(row) for row in code.matrix]
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(self._size, self._size)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        # light tile, dark modules: scanners need dark-on-light contrast
        painter.setBrush(QColor(theme.TEXT_PRIMARY))
        painter.drawRoundedRect(QRectF(self.rect()), theme.RADIUS_SMALL, theme.RADIUS_SMALL)
        if not self._matrix:
            painter.setPen(QColor(theme.BG_BASE))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "QR unavailable")
            return
        n = len(self._matrix)
        cells = n + 2 * QUIET
        scale = max(1, self._size // cells)
        offset = (self._size - scale * n) // 2
        painter.setBrush(QColor(theme.BG_BASE))
        for y, row in enumerate(self._matrix):
            for x, dark in enumerate(row):
                if dark:
                    painter.drawRect(offset + x * scale, offset + y * scale, scale, scale)
