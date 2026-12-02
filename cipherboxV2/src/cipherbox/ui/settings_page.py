"""Settings page: auto-lock, verification and right-click menu integration."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..core import integration
from .common import role, user_message
from .settings import Settings
from .widgets import Card, Toast, Toggle
from .workers import run_task

AUTOLOCK_CHOICES = ((0, "Off"), (1, "1 minute"), (5, "5 minutes"), (15, "15 minutes"), (30, "30 minutes"))
DEFAULT_AUTOLOCK_MINUTES = 5


def _setting_row(title: str, description: str, control: QWidget) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(16)
    text = QVBoxLayout()
    text.setSpacing(2)
    text.addWidget(QLabel(title))
    desc = role(QLabel(description), "tertiary")
    desc.setWordWrap(True)
    text.addWidget(desc)
    row.addLayout(text, 1)
    row.addWidget(control)
    return row


class SettingsPage(QWidget):
    autolock_changed = pyqtSignal(int)

    def __init__(self, settings: Settings, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._settings = settings
        self._job = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(16)
        root.addWidget(role(QLabel("Settings"), "heading"))
        root.addWidget(role(QLabel("Preferences are stored on this computer."), "secondary"))

        lock_card = Card()
        self.autolock_box = QComboBox()
        for minutes, label in AUTOLOCK_CHOICES:
            self.autolock_box.addItem(label, minutes)
        saved = int(settings.get("autolock_minutes", DEFAULT_AUTOLOCK_MINUTES, int))
        index = self.autolock_box.findData(saved)
        self.autolock_box.setCurrentIndex(index if index >= 0 else 2)
        self.autolock_box.currentIndexChanged.connect(self._on_autolock)
        lock_card.body.addLayout(_setting_row(
            "Auto-lock",
            "Clears passwords and decrypted text after this much inactivity.",
            self.autolock_box,
        ))
        root.addWidget(lock_card)

        verify_card = Card()
        self.verify_toggle = Toggle(bool(settings.get("verify", True, bool)))
        self.verify_toggle.toggled.connect(self._on_verify)
        verify_card.body.addLayout(_setting_row(
            "Verify after encrypting",
            "Reads the encrypted file back and checks it before saving. Takes extra time.",
            self.verify_toggle,
        ))
        root.addWidget(verify_card)

        menu_card = Card()
        buttons = QWidget()
        button_row = QHBoxLayout(buttons)
        button_row.setContentsMargins(0, 0, 0, 0)
        button_row.setSpacing(8)
        self.remove_btn = QPushButton("Remove")
        self.remove_btn.clicked.connect(self._remove_menu)
        self.add_btn = QPushButton("Add")
        self.add_btn.clicked.connect(self._add_menu)
        button_row.addWidget(self.remove_btn)
        button_row.addWidget(self.add_btn)
        menu_card.body.addLayout(_setting_row(
            "Right-click menu",
            "Adds Encrypt and Decrypt entries to the file manager's context menu.",
            buttons,
        ))
        self.menu_status = role(QLabel(""), "tertiary")
        self.menu_status.setWordWrap(True)
        menu_card.body.addWidget(self.menu_status)
        root.addWidget(menu_card)
        root.addStretch(1)
        self._refresh_menu_state()

    # ----------------------------------------------------------------- values

    def autolock_minutes(self) -> int:
        return int(self.autolock_box.currentData())

    def verify_enabled(self) -> bool:
        return self.verify_toggle.isChecked()

    def _on_autolock(self, _index: int) -> None:
        minutes = self.autolock_minutes()
        self._settings.set("autolock_minutes", minutes)
        self.autolock_changed.emit(minutes)

    def _on_verify(self, checked: bool) -> None:
        self._settings.set("verify", bool(checked))

    # ------------------------------------------------------------- right-click

    def _refresh_menu_state(self) -> None:
        if not integration.is_supported():
            self.add_btn.setEnabled(False)
            self.remove_btn.setEnabled(False)
            self.menu_status.setText("Not available on this operating system.")
            return
        installed = integration.is_installed()
        busy = self._job is not None
        self.add_btn.setEnabled(not busy)
        self.remove_btn.setEnabled(installed and not busy)
        self.menu_status.setText("Entries are installed." if installed else "Entries are not installed.")

    def _add_menu(self) -> None:
        self._run(integration.install, "Right-click menu entries added.")

    def _remove_menu(self) -> None:
        self._run(integration.uninstall, "Right-click menu entries removed.")

    def _run(self, action, success: str) -> None:
        if self._job is not None:
            return

        def job(ctx):
            action()
            return success

        self._job = run_task(
            job,
            on_result=self._on_result,
            on_error=self._on_error,
            on_done=self._on_done,
            owner=self,
        )
        self._refresh_menu_state()

    def _on_result(self, message: str) -> None:
        Toast.show_message(self.window(), message)

    def _on_error(self, raw: str) -> None:
        Toast.show_message(self.window(), user_message(raw), kind="error", ms=5000)

    def _on_done(self) -> None:
        self._job = None
        self._refresh_menu_state()
