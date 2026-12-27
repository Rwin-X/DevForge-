"""Render the drawing to PNG, SVG or PDF."""
from PyQt6.QtCore import QMarginsF, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter
from PyQt6.QtSvg import QSvgGenerator

from . import theme


def render(scene, path: str, kind: str) -> None:
    scene.clearSelection()
    area = scene.itemsBoundingRect().adjusted(-30, -30, 30, 30)
    if not scene.items_by_id:
        raise ValueError("There is nothing to export.")

    def draw(painter, target: QRectF):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(target, QColor(theme.BG_SUNKEN))
        scene.render(painter, target, area, Qt.AspectRatioMode.KeepAspectRatio)

    painter = QPainter()
    if kind == "png":
        scale = min(2.0, 8000 / max(area.width(), area.height()))
        device = QImage(QSize(round(area.width() * scale), round(area.height() * scale)),
                        QImage.Format.Format_ARGB32)
    elif kind == "svg":
        device = QSvgGenerator()
        device.setFileName(path)
        device.setSize(area.size().toSize())
        device.setViewBox(QRectF(0, 0, area.width(), area.height()))
    else:
        device = QPdfWriter(path)
        device.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Landscape,
                                         QMarginsF(8, 8, 8, 8)))
    if not painter.begin(device):
        raise ValueError("The file could not be written.")
    size = (area.width(), area.height()) if kind == "svg" else (device.width(), device.height())
    draw(painter, QRectF(0, 0, *size))
    painter.end()
    if kind == "png" and not device.save(path, "PNG"):
        raise ValueError("The file could not be written.")
