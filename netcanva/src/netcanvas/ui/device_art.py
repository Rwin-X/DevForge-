"""Device glyphs drawn with QPainter in a 48x48 space."""
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

from . import theme


def paint_device(p: QPainter, kind: str, rect: QRectF, color: str) -> None:
    p.save()
    p.translate(rect.topLeft())
    p.scale(rect.width() / 48, rect.height() / 48)
    pen = QPen(QColor(color), 2.2)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(QColor(theme.BG_ELEVATED))

    def box(x, y, w, h, r=3):
        p.drawRoundedRect(QRectF(x, y, w, h), r, r)

    def line(x1, y1, x2, y2):
        p.drawLine(QPointF(x1, y1), QPointF(x2, y2))

    def dots(y, xs):
        for x in xs:
            line(x, y, x + 0.1, y)

    if kind == "pc":
        box(6, 8, 36, 25); line(24, 33, 24, 40); line(15, 40, 33, 40)
    elif kind == "laptop":
        box(10, 11, 28, 21); line(4, 38, 44, 38)
    elif kind == "phone":
        box(15, 4, 18, 40, 4); dots(38, [24])
    elif kind == "server":
        for y in (6, 19, 32):
            box(8, y, 32, 10); dots(y + 5, [14])
    elif kind == "printer":
        box(14, 6, 20, 12); box(6, 18, 36, 16); box(14, 28, 20, 14)
    elif kind in ("hub", "l2switch", "l3switch"):
        box(4, 14, 40, 20)
        if kind == "hub":
            dots(24, [12, 20, 28, 36])
        else:
            line(12, 20, 36, 20); line(31, 17, 36, 20); line(31, 23, 36, 20)
            line(12, 28, 36, 28); line(17, 25, 12, 28); line(17, 31, 12, 28)
        if kind == "l3switch":
            line(16, 8, 32, 8); line(27, 5, 32, 8); line(27, 11, 32, 8)
    elif kind == "router":
        p.drawEllipse(QRectF(5, 5, 38, 38))
        line(13, 24, 35, 24); line(24, 13, 24, 35)
        for x, y, dx, dy in ((13, 24, 4, 3), (35, 24, -4, 3)):
            line(x, y, x + dx, y - dy); line(x, y, x + dx, y + dy)
        for x, y, dy in ((24, 13, 4), (24, 35, -4)):
            line(x, y, x - 3, y + dy); line(x, y, x + 3, y + dy)
    elif kind == "firewall":
        box(5, 9, 38, 30, 1)
        line(5, 19, 43, 19); line(5, 29, 43, 29)
        for x, y in ((18, 9), (31, 9), (12, 19), (25, 19), (37, 19), (18, 29), (31, 29)):
            line(x, y, x, y + 10)
    elif kind == "ap":
        box(9, 31, 30, 10); line(24, 31, 24, 24)
        for r in (8, 15):
            p.drawArc(QRectF(24 - r, 22 - r, 2 * r, 2 * r), 35 * 16, 110 * 16)
    elif kind == "modem":
        box(5, 22, 38, 17); line(13, 22, 9, 9); dots(30, [14, 22, 30])
    elif kind == "cloud":
        for circle in (QRectF(5, 20, 18, 18), QRectF(13, 9, 22, 24), QRectF(27, 19, 17, 19)):
            p.drawEllipse(circle)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRect(QRectF(14, 24, 22, 12.5))
        p.setPen(pen); line(14, 38, 35.5, 38)
    p.restore()


def device_icon(kind: str, size: int = 22) -> QIcon:
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    paint_device(painter, kind, QRectF(0, 0, size * 2, size * 2), theme.TEXT_PRIMARY)
    painter.end()
    return QIcon(pixmap)
