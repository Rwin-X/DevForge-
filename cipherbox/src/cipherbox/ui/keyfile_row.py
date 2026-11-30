"""Optional key file selector used by the file and text pages."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QFileDialog, QHBoxLayout, QPushButton, QWidget

from .icons import IconButton
from .settings import Settings
from .widgets import ElidedLabel

_EMPTY_TEXT = "No key file (optional second factor)"


class KeyFileRow(QWidget):
    """Shows the chosen key file name with Choose and Remove controls."""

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
        self.choose_btn = QPushButton("Key file")
        self.choose_btn.clicked.connect(self._choose)
        row.addWidget(self.label, 1)
        row.addWidget(self.clear_btn)
        row.addWidget(self.choose_btn)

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

    def _choose(self) -> None:
        start = str(self._settings.get("last_dir", str(Path.home())))
        chosen, _ = QFileDialog.getOpenFileName(self, "Select a key file", start, "All files (*)")
        if chosen:
            self.set_path(Path(chosen))
