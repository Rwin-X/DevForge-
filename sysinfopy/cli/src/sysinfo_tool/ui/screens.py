"""Describe attached displays using Qt. Must be called on the UI thread."""

from __future__ import annotations

import math

from PyQt6.QtGui import QGuiApplication


def describe_screens() -> list[dict]:
    result = []
    primary = QGuiApplication.primaryScreen()
    for screen in QGuiApplication.screens():
        ratio = screen.devicePixelRatio()
        size = screen.size()
        avail = screen.availableSize()
        phys = screen.physicalSize()
        diagonal = math.hypot(phys.width(), phys.height()) / 25.4 if phys.width() > 0 else 0
        result.append({
            "name": screen.name(),
            "primary": "Yes" if screen is primary else "No",
            "manufacturer": screen.manufacturer() or None,
            "model": screen.model() or None,
            "serial": screen.serialNumber() or None,
            "resolution": f"{round(size.width() * ratio)} x {round(size.height() * ratio)} px",
            "available": f"{round(avail.width() * ratio)} x {round(avail.height() * ratio)} px",
            "physical_mm": f"{phys.width():.0f} x {phys.height():.0f} mm ({diagonal:.1f} in diagonal)" if diagonal else None,
            "refresh": f"{screen.refreshRate():.2f} Hz",
            "logical_dpi": f"{screen.logicalDotsPerInch():.1f}",
            "physical_dpi": f"{screen.physicalDotsPerInch():.1f}",
            "pixel_ratio": f"{ratio:g}",
            "depth": f"{screen.depth()} bit",
            "orientation": screen.orientation().name,
        })
    return result
