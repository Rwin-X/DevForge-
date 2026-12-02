"""Small helpers shared by the pages."""

from __future__ import annotations

from PyQt6.QtCore import QSize
from PyQt6.QtWidgets import QLabel, QPlainTextEdit

from ..core.crypto import USER_ERROR_NAMES

_USER_ERRORS = USER_ERROR_NAMES + ("IntegrationError",)


def role(label: QLabel, name: str) -> QLabel:
    """Give a label one of the theme's text roles (heading, secondary, tertiary, mono)."""
    label.setObjectName(name)
    return label


def user_message(raw: str) -> str:
    """Turn 'TypeName: message' from a worker into text for the user."""
    name, sep, rest = raw.partition(": ")
    if sep and name in _USER_ERRORS:
        return rest
    return raw


class CompactTextEdit(QPlainTextEdit):
    """A text box whose preferred height is its minimum height.

    The default preferred height is large (about 190 px). A page with several such boxes
    then asks the scroll area for more room than it really needs and starts to scroll
    as soon as a wrapped label contains text. The box still grows with the window.
    """

    def sizeHint(self) -> QSize:
        return QSize(super().sizeHint().width(), self.minimumHeight())
