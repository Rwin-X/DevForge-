from datetime import date, timedelta

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QWidget

from .ui import theme


class Forecast(QWidget):
    def __init__(self):
        super().__init__()
        self.data = []
        self.setMinimumHeight(160)

    def paintEvent(self, event):
        p = QPainter(self)
        step, top = self.width() / 7, max([n for _, n in self.data] + [1])
        center = Qt.AlignmentFlag.AlignCenter
        for i, (day, n) in enumerate(self.data):
            h = (self.height() - 44) * n / top
            y = self.height() - 22 - h
            p.fillRect(QRectF(i * step + step * 0.3, y, step * 0.4, h), QColor(theme.ACCENT))
            p.setPen(QColor(theme.TEXT_SECONDARY))
            p.drawText(QRectF(i * step, self.height() - 20, step, 20), center, day.strftime("%a"))
            p.drawText(QRectF(i * step, y - 20, step, 18), center, str(n))


class Heatmap(QWidget):
    WEEKS = 26

    def __init__(self):
        super().__init__()
        self.data = {}
        self.setMinimumHeight(140)

    def paintEvent(self, event):
        p = QPainter(self)
        cell = min(self.width() / self.WEEKS, self.height() / 7)
        start = date.today() - timedelta(date.today().weekday() + 7 * (self.WEEKS - 1))
        top = max(self.data.values(), default=1)
        for i in range(self.WEEKS * 7):
            day = start + timedelta(i)
            if day > date.today():
                break
            n = self.data.get(day.isoformat(), 0)
            color = QColor(theme.ACCENT if n else theme.BG_HOVER)
            if n:
                color.setAlphaF(0.3 + 0.7 * n / top)
            p.fillRect(QRectF(i // 7 * cell, i % 7 * cell, cell - 3, cell - 3), color)
