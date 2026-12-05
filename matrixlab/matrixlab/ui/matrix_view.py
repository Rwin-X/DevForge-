"""Painted matrix display: right-aligned monospaced columns between thin brackets."""
from __future__ import annotations

from PyQt6.QtCore import QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

from . import theme

MONO_FAMILIES = ["JetBrains Mono", "Cascadia Mono", "Consolas", "DejaVu Sans Mono"]


def mono_font(pixel_size: int = 13) -> QFont:
    font = QFont()
    font.setFamilies(MONO_FAMILIES)
    font.setPixelSize(pixel_size)
    font.setStyleHint(QFont.StyleHint.Monospace)
    return font


class MatrixView(QWidget):
    ROW_H = 26
    PAD_X = 14
    BRACKET = 8
    GAP = 20
    PAD_Y = 6

    def __init__(self, rows: list[list[str]] | None = None, parent=None):
        super().__init__(parent)
        self._rows: list[list[str]] = []
        self._col_w: list[int] = []
        self._font = mono_font()
        self.set_data(rows or [])

    def set_data(self, rows: list[list[str]]) -> None:
        self._rows = rows
        fm = QFontMetrics(self._font)
        cols = len(rows[0]) if rows else 0
        self._col_w = [max(fm.horizontalAdvance(r[c]) for r in rows) for c in range(cols)]
        self.setFixedSize(self.sizeHint())
        self.update()

    def sizeHint(self) -> QSize:
        inner = sum(self._col_w) + self.GAP * max(0, len(self._col_w) - 1)
        width = 2 * (self.BRACKET + self.PAD_X) + inner
        height = max(1, len(self._rows)) * self.ROW_H + 2 * self.PAD_Y
        return QSize(width, height)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, arm = self.width() - 1.0, self.height() - 1.0, 6.0
        pen = QPen(QColor(theme.TEXT_TERTIARY), 1.4)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for x, d in ((1.0, 1.0), (w, -1.0)):
            path = QPainterPath()
            path.moveTo(x + d * arm, 1.0)
            path.lineTo(x, 1.0)
            path.lineTo(x, h)
            path.lineTo(x + d * arm, h)
            p.drawPath(path)
        p.setFont(self._font)
        p.setPen(QColor(theme.TEXT_PRIMARY))
        y = float(self.PAD_Y)
        for row in self._rows:
            x = float(self.BRACKET + self.PAD_X)
            for text, cw in zip(row, self._col_w):
                p.drawText(QRectF(x, y, cw, self.ROW_H),
                           Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, text)
                x += cw + self.GAP
            y += self.ROW_H
        p.end()
