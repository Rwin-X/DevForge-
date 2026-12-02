"""Optional key file selector used by the file and text pages."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QFileDialog, QHBoxLayout, QPushButton, QWidget

from ..core.crypto import CryptoError
from ..core.generate import create_keyfile
from .common import user_message
from .icons import IconButton
from .settings import Settings
from .widgets import ElidedLabel, Toast

_EMPTY_TEXT = "No key file (optional second factor)"


class KeyFileRow(QWidget):
    """Shows the chosen key file name with Choose, Create and Remove controls."""

    changed = pyqtSignal()

    def __init__(self, settings: Settings, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._settings = settings
        self._path: Optional[Path] = None

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.label = ElidedLabel(_EMPTY_TEXT)
        self.label.setObjectName("secondary")
        self.clear_btn = IconButton("close", size=28, icon_size=12, tooltip="Remove key file")
        self.clear_btn.clicked.connect(self.clear)
        self.clear_btn.hide()
        self.choose_btn = QPushButton("Choose")
        self.choose_btn.setToolTip("Use an existing file as the key file")
        self.choose_btn.clicked.connect(self._choose)
        self.create_btn = QPushButton("Create")
        self.create_btn.setToolTip("Generate a new random key file")
        self.create_btn.clicked.connect(self._create)
        row.addWidget(self.label, 1)
        row.addWidget(self.clear_btn)
        row.addWidget(self.choose_btn)
        row.addWidget(self.create_btn)

    def path(self) -> Optional[Path]:
        return self._path

    def set_path(self, path: Optional[Path]) -> None:
        self._path = path
        self.label.setText(path.name if path is not None else _EMPTY_TEXT)
        self.clear_btn.setVisible(path is not None)
        self.changed.emit()

    def clear(self) -> None:
        if self._path is not None:
            self.set_path(None)

    def _start_dir(self) -> str:
        return str(self._settings.get("last_dir", str(Path.home())))

    def _choose(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(self, "Select a key file", self._start_dir(), "All files (*)")
        if chosen:
            self.set_path(Path(chosen))

    def _create(self) -> None:
        suggestion = str(Path(self._start_dir()) / "cipherbox.key")
        chosen, _ = QFileDialog.getSaveFileName(
            self, "Create a key file", suggestion, "Key files (*.key);;All files (*)",
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if chosen:
            self.create_at(Path(chosen))

    def create_at(self, path: Path) -> None:
        """Generate a new key file at `path` and select it. Never overwrites a file."""
        try:
            create_keyfile(path)
        except CryptoError as exc:
            Toast.show_message(self.window(), user_message(f"{type(exc).__name__}: {exc}"), kind="error", ms=5000)
            return
        self.set_path(path)
        Toast.show_message(
            self.window(), "Key file created. Keep a backup copy; without it the data cannot be opened.",
            ms=6000,
        )
