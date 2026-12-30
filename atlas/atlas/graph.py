from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QWidget

from .ui import theme


class Graph(QWidget):
    opened = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.names, self.edges, self.points, self.current = [], [], [], None

    def place(self, index):
        x, y = self.points[index]
        return QPointF(70 + x * (self.width() - 140), 40 + y * (self.height() - 80))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QColor(theme.TEXT_SECONDARY))
        for i, j in self.edges:
            p.drawLine(self.place(i), self.place(j))
        for i, name in enumerate(self.names):
            point = self.place(i)
            radius = 6 + min(10, 2 * sum(i in edge for edge in self.edges))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.ACCENT if name == self.current else theme.TEXT_SECONDARY))
            p.drawEllipse(point, radius, radius)
            p.setPen(QColor(theme.TEXT_PRIMARY))
            p.drawText(QRectF(point.x() - 80, point.y() + radius + 2, 160, 20), Qt.AlignmentFlag.AlignCenter, name)

    def mousePressEvent(self, event):
        for i, name in enumerate(self.names):
            if (self.place(i) - event.position()).manhattanLength() < 24:
                self.opened.emit(name)
                return
