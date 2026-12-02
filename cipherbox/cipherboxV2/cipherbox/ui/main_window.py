"""Main window: sidebar navigation with Encrypt, Decrypt, Text and Settings pages."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QScrollArea, QStackedWidget, QWidget

from ..core.crypto import SUFFIX
from .autolock import AutoLock
from .frameless import FramelessWindow
from .pages import CipherPage
from .settings import Settings
from .settings_page import SettingsPage
from .text_page import TextPage
from .widgets import SidebarNav, Toast

APP_NAME = "cipherbox"


def _scrollable(page: QWidget) -> QScrollArea:
    """Let a page scroll on small windows instead of squeezing or clipping its content."""
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(page)
    return area


class MainWindow(FramelessWindow):
    def __init__(self) -> None:
        super().__init__("CipherBox")
        self._settings = Settings(APP_NAME)

        self.nav = SidebarNav(width=160)
        self.nav.add_item("encrypt", "lock", "Encrypt")
        self.nav.add_item("decrypt", "eye", "Decrypt")
        self.nav.add_item("text", "edit", "Text")
        self.nav.add_item("settings", "settings", "Settings")

        self.pages: dict[str, QWidget] = {
            "encrypt": CipherPage(True, self._settings),
            "decrypt": CipherPage(False, self._settings),
            "text": TextPage(self._settings),
            "settings": SettingsPage(self._settings),
        }
        self._order = list(self.pages)
        self.stack = QStackedWidget()
        for page in self.pages.values():
            self.stack.addWidget(_scrollable(page))

        central = QWidget()
        row = QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self.nav)
        row.addWidget(self.stack, 1)
        self.set_content(central)

        self.nav.changed.connect(self._on_nav)
        self.nav.set_current("encrypt")

        self.autolock = AutoLock(self)
        self.autolock.lock_requested.connect(self._lock_all)
        settings_page: SettingsPage = self.pages["settings"]  # type: ignore[assignment]
        settings_page.autolock_changed.connect(self.autolock.set_minutes)
        self.autolock.set_minutes(settings_page.autolock_minutes())

        self.setMinimumSize(680, 520)
        self.resize(900, 760)
        self._settings.restore_geometry(self)

    def _on_nav(self, key: str) -> None:
        self.stack.setCurrentIndex(self._order.index(key))

    def current_page(self) -> QWidget:
        return self.pages[self._order[self.stack.currentIndex()]]

    def open_paths(self, paths: Iterable[Path]) -> None:
        """Queue files or folders, for example from the command line or a right-click menu."""
        existing = [Path(p) for p in paths if Path(p).exists()]
        if not existing:
            return
        decrypting = all(p.is_file() and p.suffix.lower() == SUFFIX for p in existing)
        key = "decrypt" if decrypting else "encrypt"
        self.nav.set_current(key)
        self.pages[key].add_sources(existing)  # type: ignore[attr-defined]

    def open_path(self, path: Path) -> None:
        self.open_paths([Path(path)])

    def _lock_all(self) -> None:
        busy = [p for p in self.pages.values() if getattr(p, "is_busy", lambda: False)()]
        if busy:
            self.autolock.restart()  # try again later, never interrupt running work
            return
        for page in self.pages.values():
            lock = getattr(page, "lock", None)
            if lock is not None:
                lock()
        Toast.show_message(self, "Locked after inactivity. Passwords were cleared.", ms=3500)

    def closeEvent(self, event) -> None:
        self._settings.save_geometry(self)
        super().closeEvent(event)
