"""Main window: sidebar navigation with an Encrypt and a Decrypt page."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtWidgets import QHBoxLayout, QStackedWidget, QWidget

from ..core.crypto import SUFFIX
from .frameless import FramelessWindow
from .pages import CipherPage
from .settings import Settings
from .text_page import TextPage
from .widgets import SidebarNav

APP_NAME = "cipherbox"


class MainWindow(FramelessWindow):
    def __init__(self) -> None:
        super().__init__("CipherBox")
        self._settings = Settings(APP_NAME)

        self.nav = SidebarNav(width=160)
        self.nav.add_item("encrypt", "lock", "Encrypt")
        self.nav.add_item("decrypt", "eye", "Decrypt")
        self.nav.add_item("text", "edit", "Text")

        self.pages = {
            "encrypt": CipherPage(True, self._settings),
            "decrypt": CipherPage(False, self._settings),
            "text": TextPage(self._settings),
        }
        self.stack = QStackedWidget()
        self._order = list(self.pages)
        for page in self.pages.values():
            self.stack.addWidget(page)

        central = QWidget()
        row = QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self.nav)
        row.addWidget(self.stack, 1)
        self.set_content(central)

        self.nav.changed.connect(self._on_nav)
        self.nav.set_current("encrypt")
        self.setMinimumSize(680, 700)
        self.resize(880, 720)
        self._settings.restore_geometry(self)

    def _on_nav(self, key: str) -> None:
        self.stack.setCurrentIndex(self._order.index(key))

    def open_path(self, path: Path) -> None:
        """Preselect a file, for example from the command line."""
        path = Path(path)
        if not path.is_file():
            return
        key = "decrypt" if path.suffix.lower() == SUFFIX else "encrypt"
        self.nav.set_current(key)
        self.pages[key].set_source(path)

    def closeEvent(self, event) -> None:
        self._settings.save_geometry(self)
        super().closeEvent(event)
