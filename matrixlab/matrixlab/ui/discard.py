"""Remove a widget from the screen immediately, then free it."""
from __future__ import annotations

from PyQt6.QtWidgets import QWidget


def discard(widget: QWidget) -> None:
    widget.hide()
    widget.setParent(None)
    widget.deleteLater()
