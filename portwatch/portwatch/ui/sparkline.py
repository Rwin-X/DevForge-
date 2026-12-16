"""Tiny QPainter line chart for a rolling series of integers."""
from __future__ import annotations

from collections import deque

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

from . import style


class Sparkline(QWidget):
    def __init__(self, maxlen: int = 120) -> None:
        super().__init__()
        self._values: deque[int] = deque(maxlen=maxlen)
        self.setFixedHeight(48)

    def push(self, value: int) -> None:
        self._values.append(value)
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QColor(style.BORDER))
        p.setBrush(QColor(style.BG_SUNKEN))
        p.drawRoundedRect(box, 8, 8)
        if len(self._values) < 2:
            return
        lo, hi = min(self._values), max(self._values)
        span = max(hi - lo, 1)
        inner = box.adjusted(10, 10, -10, -10)
        step = inner.width() / (self._values.maxlen - 1)
        x0 = inner.right() - step * (len(self._values) - 1)
        pts = [
            QPointF(x0 + i * step, inner.bottom() - (v - lo) / span * inner.height())
            for i, v in enumerate(self._values)
        ]
        line = QPainterPath(pts[0])
        for pt in pts[1:]:
            line.lineTo(pt)
        area = QPainterPath(line)
        area.lineTo(pts[-1].x(), inner.bottom())
        area.lineTo(pts[0].x(), inner.bottom())
        area.closeSubpath()
        p.fillPath(area, QColor(94, 224, 192, 28))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(style.ACCENT), 1.5))
        p.drawPath(line)
