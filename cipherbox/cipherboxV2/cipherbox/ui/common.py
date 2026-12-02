"""Small helpers shared by the pages."""

from __future__ import annotations

from PyQt6.QtWidgets import QLabel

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
