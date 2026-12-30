"""Typed settings in a portable INI file, plus window geometry persistence."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PyQt6.QtCore import QByteArray, QSettings
from PyQt6.QtWidgets import QWidget


class Settings:
    def __init__(self, app_name: str, *, org: str | None = None, path: str | Path | None = None):
        if path is not None:
            self._qs = QSettings(str(path), QSettings.Format.IniFormat)
        else:
            self._qs = QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope, org or app_name, app_name)

    def get(self, key: str, default: Any = None, type_: type | None = None) -> Any:
        """Pass type_ for bool/int/float so INI strings are converted back correctly."""
        if type_ is None:
            return self._qs.value(key, default)
        return self._qs.value(key, default, type=type_)

    def set(self, key: str, value: Any) -> None:
        self._qs.setValue(key, value)
        self._qs.sync()

    def remove(self, key: str) -> None:
        self._qs.remove(key)

    def save_geometry(self, window: QWidget, key: str = "window/geometry") -> None:
        self._qs.setValue(key, window.saveGeometry())
        self._qs.sync()

    def restore_geometry(self, window: QWidget, key: str = "window/geometry") -> bool:
        data = self._qs.value(key)
        return bool(isinstance(data, QByteArray) and window.restoreGeometry(data))
