"""Procedural line icons (24x24 grid) and IconButton. Zero image assets, recolorable."""

from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PyQt6.QtWidgets import QAbstractButton, QApplication

from . import theme

_ICONS: dict[str, Callable[[QPainter], None]] = {}
_FILLED = {"play", "pause", "stop", "dot"}


def _reg(name: str):
    def deco(fn):
        _ICONS[name] = fn
        return fn

    return deco


def _ln(p: QPainter, x1, y1, x2, y2) -> None:
    p.drawLine(QPointF(x1, y1), QPointF(x2, y2))


def _poly(flat) -> QPolygonF:
    return QPolygonF([QPointF(flat[i], flat[i + 1]) for i in range(0, len(flat), 2)])


def _pl(p: QPainter, *flat) -> None:
    """Open polyline from flat x, y, x, y ... coordinates."""
    p.drawPolyline(_poly(flat))


def _pg(p: QPainter, *flat) -> None:
    """Closed polygon from flat x, y, x, y ... coordinates."""
    p.drawPolygon(_poly(flat))


@_reg("close")
def _close(p): _ln(p, 6, 6, 18, 18); _ln(p, 18, 6, 6, 18)
@_reg("minimize")
def _minimize(p): _ln(p, 5, 12, 19, 12)
@_reg("maximize")
def _maximize(p): p.drawRect(QRectF(5.5, 5.5, 13, 13))
@_reg("restore")
def _restore(p): p.drawRect(QRectF(5.5, 8.5, 10, 10)); _pl(p, 8.5, 8.5, 8.5, 5.5, 18.5, 5.5, 18.5, 15.5, 15.5, 15.5)
@_reg("plus")
def _plus(p): _ln(p, 12, 5, 12, 19); _ln(p, 5, 12, 19, 12)
@_reg("minus")
def _minus(p): _ln(p, 5, 12, 19, 12)
@_reg("check")
def _check(p): _pl(p, 5, 12.5, 10, 17.5, 19, 7.5)
@_reg("chevron_down")
def _cd(p): _pl(p, 6, 9, 12, 15, 18, 9)
@_reg("chevron_up")
def _cu(p): _pl(p, 6, 15, 12, 9, 18, 15)
@_reg("chevron_right")
def _cr(p): _pl(p, 9, 6, 15, 12, 9, 18)
@_reg("chevron_left")
def _cl(p): _pl(p, 15, 6, 9, 12, 15, 18)
@_reg("menu")
def _menu(p): _ln(p, 4, 7, 20, 7); _ln(p, 4, 12, 20, 12); _ln(p, 4, 17, 20, 17)
@_reg("search")
def _search(p): p.drawEllipse(QPointF(10.5, 10.5), 6, 6); _ln(p, 15, 15, 20, 20)
@_reg("play")
def _play(p): _pg(p, 8, 5.5, 19, 12, 8, 18.5)
@_reg("pause")
def _pause(p): p.drawRoundedRect(QRectF(6.5, 5, 4, 14), 1, 1); p.drawRoundedRect(QRectF(13.5, 5, 4, 14), 1, 1)
@_reg("stop")
def _stop(p): p.drawRoundedRect(QRectF(6.5, 6.5, 11, 11), 1.5, 1.5)
@_reg("dot")
def _dot(p): p.drawEllipse(QPointF(12, 12), 4, 4)
@_reg("folder")
def _folder(p): p.drawRoundedRect(QRectF(3.5, 7.5, 17, 11.5), 2, 2); _pl(p, 3.5, 7.5, 3.5, 5.5, 9.5, 5.5, 11.5, 7.5)
@_reg("file")
def _file(p): _pg(p, 6, 3.5, 14, 3.5, 18.5, 8, 18.5, 20.5, 6, 20.5); _pl(p, 14, 3.5, 14, 8, 18.5, 8)
@_reg("trash")
def _trash(p): _ln(p, 4.5, 7, 19.5, 7); _pl(p, 9, 7, 9, 4.5, 15, 4.5, 15, 7); _pl(p, 6.5, 7, 7.5, 20, 16.5, 20, 17.5, 7)
@_reg("copy")
def _copy(p): p.drawRoundedRect(QRectF(9, 9, 11, 11.5), 2, 2); _pl(p, 15, 5.5, 6, 5.5, 6, 15)
@_reg("edit")
def _edit(p): _pg(p, 4, 20, 4, 16, 16, 4, 20, 8, 8, 20); _ln(p, 13, 7, 17, 11)
@_reg("eye")
def _eye(p):
    path = QPainterPath(QPointF(2.5, 12))
    path.quadTo(QPointF(12, 3.5), QPointF(21.5, 12))
    path.quadTo(QPointF(12, 20.5), QPointF(2.5, 12))
    p.drawPath(path)
    p.drawEllipse(QPointF(12, 12), 3, 3)
@_reg("eye_off")
def _eye_off(p): _eye(p); _ln(p, 5, 19, 19, 5)
@_reg("lock")
def _lock(p):
    p.drawRoundedRect(QRectF(5.5, 11, 13, 9), 2, 2)
    path = QPainterPath(QPointF(8.5, 11))
    path.lineTo(8.5, 8.5)
    path.arcTo(QRectF(8.5, 4.5, 7, 8), 180, -180)
    path.lineTo(15.5, 11)
    p.drawPath(path)
@_reg("shield")
def _shield(p):
    path = QPainterPath(QPointF(12, 3.5))
    path.lineTo(19.5, 6.5); path.lineTo(19.5, 12)
    path.cubicTo(QPointF(19.5, 16.5), QPointF(16, 19.2), QPointF(12, 20.5))
    path.cubicTo(QPointF(8, 19.2), QPointF(4.5, 16.5), QPointF(4.5, 12))
    path.lineTo(4.5, 6.5); path.closeSubpath()
    p.drawPath(path)
@_reg("info")
def _info(p): p.drawEllipse(QPointF(12, 12), 8.5, 8.5); _ln(p, 12, 11, 12, 16.5); _ln(p, 12, 7.8, 12, 7.9)
@_reg("alert")
def _alert(p): _pg(p, 12, 4, 21, 19.5, 3, 19.5); _ln(p, 12, 10, 12, 14); _ln(p, 12, 16.8, 12, 16.9)
@_reg("settings")
def _settings(p):
    _ln(p, 4, 8, 7, 8); _ln(p, 11, 8, 20, 8); p.drawEllipse(QPointF(9, 8), 2, 2)
    _ln(p, 4, 16, 12, 16); _ln(p, 16, 16, 20, 16); p.drawEllipse(QPointF(14, 16), 2, 2)
@_reg("refresh")
def _refresh(p):
    box = QRectF(5, 5, 14, 14)
    path = QPainterPath()
    path.arcMoveTo(box, 40)
    path.arcTo(box, 40, 280)
    p.drawPath(path)
    _pl(p, 17.8, 3.8, 17.8, 8, 13.6, 8)
@_reg("download")
def _download(p): _ln(p, 12, 4, 12, 15); _pl(p, 7, 10.5, 12, 15.5, 17, 10.5); _pl(p, 5, 19.5, 19, 19.5)
@_reg("upload")
def _upload(p): _ln(p, 12, 16, 12, 5); _pl(p, 7, 9.5, 12, 4.5, 17, 9.5); _pl(p, 5, 19.5, 19, 19.5)

@_reg("grid")
def _grid(p):
    for x in (4.5, 13.5):
        for y in (4.5, 13.5):
            p.drawRoundedRect(QRectF(x, y, 6, 6), 1.2, 1.2)
@_reg("flask")
def _flask(p): _pl(p, 9.5, 3.5, 9.5, 10, 4.5, 19, 19.5, 19, 14.5, 10, 14.5, 3.5); _ln(p, 8, 3.5, 16, 3.5)
@_reg("chip")
def _chip(p):
    p.drawRoundedRect(QRectF(7, 7, 10, 10), 1.5, 1.5)
    for v in (10, 14):
        _ln(p, v, 3.5, v, 7); _ln(p, v, 17, v, 20.5); _ln(p, 3.5, v, 7, v); _ln(p, 17, v, 20.5, v)
@_reg("sparkle")
def _sparkle(p): _pg(p, 12, 3.5, 14, 10, 20.5, 12, 14, 14, 12, 20.5, 10, 14, 3.5, 12, 10, 10)
@_reg("database")
def _database(p):
    p.drawEllipse(QRectF(5, 4, 14, 5)); _ln(p, 5, 6.5, 5, 17.5); _ln(p, 19, 6.5, 19, 17.5)
    _pl(p, 5, 17.5, 8, 19.5, 12, 20, 16, 19.5, 19, 17.5); _pl(p, 5, 12, 8, 14, 12, 14.5, 16, 14, 19, 12)
@_reg("chart")
def _chart(p): _pl(p, 4.5, 4.5, 4.5, 19.5, 19.5, 19.5); _pl(p, 8, 15, 11.5, 10.5, 14.5, 13, 19, 7)

ICON_NAMES = tuple(sorted(_ICONS))


def paint_icon(painter: QPainter, name: str, rect: QRectF, color: QColor | str, stroke: float = 1.8) -> None:
    """Draw icon `name` into `rect`. Strokes scale with the rect."""
    if name not in _ICONS:
        raise ValueError(f"unknown icon: {name}")
    c = QColor(color)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(rect.topLeft())
    painter.scale(rect.width() / 24.0, rect.height() / 24.0)
    if name in _FILLED:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(c)
    else:
        painter.setPen(QPen(c, stroke, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
    _ICONS[name](painter)
    painter.restore()


def _dpr() -> float:
    screen = QApplication.primaryScreen()
    return screen.devicePixelRatio() if screen is not None else 1.0


def icon_pixmap(name: str, color: QColor | str = theme.TEXT_SECONDARY, size: int = 18) -> QPixmap:
    if name not in _ICONS:  # validate first: raising while a QPainter is active crashes Qt
        raise ValueError(f"unknown icon: {name}")
    ratio = _dpr()
    pix = QPixmap(int(size * ratio), int(size * ratio))
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    try:
        paint_icon(painter, name, QRectF(0, 0, size, size), color)
    finally:
        painter.end()
    return pix


def make_icon(name: str, size: int = 18) -> QIcon:
    """QIcon with normal, hover (Active), disabled and checked (On) variants."""
    icon = QIcon()
    for mode, color in (
        (QIcon.Mode.Normal, theme.TEXT_SECONDARY),
        (QIcon.Mode.Active, theme.TEXT_PRIMARY),
        (QIcon.Mode.Disabled, theme.TEXT_TERTIARY),
    ):
        icon.addPixmap(icon_pixmap(name, color, size), mode, QIcon.State.Off)
    icon.addPixmap(icon_pixmap(name, theme.ACCENT, size), QIcon.Mode.Normal, QIcon.State.On)
    return icon


class IconButton(QAbstractButton):
    """Flat painted icon button. Hover = fill change; checked = accent icon; danger = red fill."""

    def __init__(self, name: str, *, size: int = 32, icon_size: int = 16, tooltip: str = "",
                 checkable: bool = False, danger: bool = False, parent=None):
        super().__init__(parent)
        self._name = name
        self._icon_size = icon_size
        self._danger = danger
        self.setCheckable(checkable)
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._key_focus = False
        if tooltip:
            self.setToolTip(tooltip)

    def focusInEvent(self, event) -> None:
        # Ring only for keyboard focus; the initial window focus must not look like a selection.
        self._key_focus = event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason)
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self._key_focus = False
        super().focusOutEvent(event)

    def set_icon_name(self, name: str) -> None:
        self._name = name
        self.update()

    def enterEvent(self, event) -> None:
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        enabled = self.isEnabled()
        hot = enabled and (self.underMouse() or self.isDown())
        full = QRectF(self.rect())
        if hot:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.DANGER if self._danger else theme.BG_HOVER))
            painter.drawRoundedRect(full, 6, 6)
        if not enabled:
            color = theme.TEXT_TERTIARY
        elif hot:
            color = theme.TEXT_PRIMARY
        elif self.isChecked():
            color = theme.ACCENT
        else:
            color = theme.TEXT_SECONDARY
        s = self._icon_size
        paint_icon(painter, self._name, QRectF((self.width() - s) / 2, (self.height() - s) / 2, s, s), color)
        if self._key_focus:
            painter.setPen(QPen(QColor(theme.ACCENT), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(full.adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
