"""Application-specific icons, registered into the kit's procedural icon set (24x24 grid)."""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF

from .icons import _ln, _pl, _reg

APP_ICON_NAMES = ("overview", "cpu", "memory", "disk", "display", "network", "battery", "thermometer", "tasks", "arrows")


@_reg("overview")
def _overview(p):
    for x, y in ((4.5, 4.5), (13.5, 4.5), (4.5, 13.5), (13.5, 13.5)):
        p.drawRoundedRect(QRectF(x, y, 6, 6), 1.2, 1.2)


@_reg("cpu")
def _cpu(p):
    p.drawRoundedRect(QRectF(6.5, 6.5, 11, 11), 1.5, 1.5)
    p.drawRect(QRectF(10, 10, 4, 4))
    for v in (9.5, 14.5):
        _ln(p, v, 3.5, v, 6.5)
        _ln(p, v, 17.5, v, 20.5)
        _ln(p, 3.5, v, 6.5, v)
        _ln(p, 17.5, v, 20.5, v)


@_reg("memory")
def _memory(p):
    p.drawRoundedRect(QRectF(3.5, 7.5, 17, 8), 1.2, 1.2)
    for x in (7, 11, 15):
        _ln(p, x, 10.5, x, 12.5)
    for x in (6.5, 10, 14, 17.5):
        _ln(p, x, 15.5, x, 18.5)


@_reg("disk")
def _disk(p):
    p.drawRoundedRect(QRectF(4.5, 5.5, 15, 13), 2, 2)
    _ln(p, 4.5, 13.5, 19.5, 13.5)
    p.drawEllipse(QPointF(16, 16), 0.8, 0.8)


@_reg("display")
def _display(p):
    p.drawRoundedRect(QRectF(3.5, 5, 17, 11), 1.5, 1.5)
    _ln(p, 12, 16, 12, 19.5)
    _ln(p, 8.5, 19.5, 15.5, 19.5)


@_reg("network")
def _network(p):
    p.drawEllipse(QPointF(12, 6.5), 2.2, 2.2)
    p.drawEllipse(QPointF(6, 17.5), 2.2, 2.2)
    p.drawEllipse(QPointF(18, 17.5), 2.2, 2.2)
    _ln(p, 11, 8.6, 7, 15.5)
    _ln(p, 13, 8.6, 17, 15.5)
    _ln(p, 8.4, 17.5, 15.6, 17.5)


@_reg("battery")
def _battery(p):
    p.drawRoundedRect(QRectF(3.5, 8, 15, 8), 1.5, 1.5)
    _ln(p, 20.5, 10.5, 20.5, 13.5)
    _ln(p, 7, 12, 11, 12)


@_reg("thermometer")
def _thermometer(p):
    p.drawRoundedRect(QRectF(10.2, 3.5, 3.6, 11), 1.8, 1.8)
    p.drawEllipse(QPointF(12, 17.5), 3, 3)
    _ln(p, 12, 8, 12, 15)


@_reg("tasks")
def _tasks(p):
    _ln(p, 4.5, 7, 19.5, 7)
    _ln(p, 4.5, 12, 15, 12)
    _ln(p, 4.5, 17, 10, 17)


@_reg("arrows")
def _arrows(p):
    _ln(p, 4, 9, 20, 9)
    _pl(p, 16.5, 5.5, 20, 9, 16.5, 12.5)
    _ln(p, 20, 16, 4, 16)
    _pl(p, 7.5, 12.5, 4, 16, 7.5, 19.5)
