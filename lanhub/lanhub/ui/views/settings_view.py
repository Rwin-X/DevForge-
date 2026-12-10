"""Preferences: sharing folder, port, permissions, PIN, upload limit."""
from __future__ import annotations

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (QFileDialog, QHBoxLayout, QPushButton, QSpinBox, QVBoxLayout, QWidget)

from ..icons import IconButton
from ..model import AppModel
from ..widgets import Card, ElidedLabel, PasswordField, Toast, Toggle
from .common import page_header, page_layout, text

MIN_PIN = 4


class _Row(QWidget):
    """Title and hint on the left, a control on the right."""

    def __init__(self, title: str, hint: str = ""):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(text(title))
        if hint:
            col.addWidget(text(hint, "tertiary", wrap=True))
        row.addLayout(col, 1)
        self.right = QHBoxLayout()
        self.right.setSpacing(8)
        row.addLayout(self.right)

    def add(self, widget: QWidget) -> QWidget:
        self.right.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
        return widget


class SettingsView(QWidget):
    def __init__(self, model: AppModel):
        super().__init__()
        self.model = model
        root = page_layout(self)
        head, caption = page_header("Settings")
        caption.setText("Changes apply immediately")
        root.addLayout(head)

        # ---- sharing
        share = Card(padding=(18, 16, 18, 16), spacing=14)
        share.body.addWidget(text("Sharing", "secondary"))

        r = _Row("Shared folder", "Files in this folder are what visitors see")
        self.folder = ElidedLabel()
        self.folder.setObjectName("mono")
        self.folder.setMaximumWidth(260)
        r.add(self.folder)
        change = QPushButton("Change")
        change.clicked.connect(self._pick_folder)
        r.add(change)
        r.add(self._icon_btn("folder", "Open folder", self._open_folder))
        share.body.addWidget(r)

        r = _Row("Port", "Visitors connect to this port on your computer")
        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setFixedWidth(110)
        self.port.editingFinished.connect(self._on_port)
        r.add(self.port)
        share.body.addWidget(r)

        r = _Row("Start sharing when the app opens")
        self.autostart = Toggle()
        self.autostart.setProperty("option", "autostart")
        self.autostart.clicked.connect(self._on_autostart)
        r.add(self.autostart)
        share.body.addWidget(r)
        root.addWidget(share)

        # ---- access
        access = Card(padding=(18, 16, 18, 16), spacing=14)
        access.body.addWidget(text("Access", "secondary"))
        self.flags: dict[str, Toggle] = {}
        for key, title, hint in (
            ("allow_upload", "Allow uploads", "Visitors can send files to this computer"),
            ("allow_download", "Allow downloads", "Visitors can save files from the hub"),
            ("allow_delete", "Allow deleting from the browser", "Off by default. Deleting is permanent"),
        ):
            r = _Row(title, hint)
            toggle = Toggle()
            toggle.setProperty("option", key)
            toggle.clicked.connect(self._on_flag)
            self.flags[key] = toggle
            r.add(toggle)
            access.body.addWidget(r)

        r = _Row("PIN", f"Visitors must enter it in the browser. At least {MIN_PIN} characters")
        self.pin_state = text("", "tertiary")
        r.add(self.pin_state)
        self.pin = PasswordField("New PIN")
        self.pin.setFixedWidth(150)
        self.pin.returnPressed.connect(self._set_pin)
        r.add(self.pin)
        self.pin_set = QPushButton("Set")
        self.pin_set.clicked.connect(self._set_pin)
        r.add(self.pin_set)
        self.pin_clear = QPushButton("Remove")
        self.pin_clear.setObjectName("danger")
        self.pin_clear.clicked.connect(self._clear_pin)
        r.add(self.pin_clear)
        access.body.addWidget(r)

        r = _Row("Largest upload", "Per file. Browsers can still send big files, up to this size")
        self.limit = QSpinBox()
        self.limit.setRange(0, 1_000_000)
        self.limit.setSuffix(" MB")
        self.limit.setSpecialValueText("Unlimited")
        self.limit.setFixedWidth(130)
        self.limit.editingFinished.connect(self._on_limit)
        r.add(self.limit)
        access.body.addWidget(r)
        access.body.addWidget(text(
            "Traffic uses plain HTTP, so it is visible to anyone on the same network. "
            "Share only on networks you trust, and set a PIN.", "tertiary", wrap=True))
        root.addWidget(access)
        root.addStretch(1)

        model.config_changed.connect(self.sync)
        self.sync()

    @staticmethod
    def _icon_btn(name: str, tip: str, slot) -> IconButton:
        b = IconButton(name, tooltip=tip)
        b.clicked.connect(slot)
        return b

    # ------------------------------------------------------------ sync
    def sync(self) -> None:
        cfg = self.model.config
        self.folder.setText(str(self.model.store.root))
        for widget, value in ((self.port, cfg.port), (self.limit, cfg.max_upload_mb)):
            widget.blockSignals(True)
            widget.setValue(value)
            widget.blockSignals(False)
        for key, toggle in self.flags.items():
            toggle.blockSignals(True)
            toggle.setChecked(getattr(cfg, key))
            toggle.blockSignals(False)
        self.autostart.blockSignals(True)
        self.autostart.setChecked(self.model.settings.get("autostart", False, bool))
        self.autostart.blockSignals(False)
        locked = bool(cfg.pin_hash)
        self.pin_state.setText("Active" if locked else "Not set")
        self.pin_clear.setVisible(locked)
        self.pin_set.setText("Change" if locked else "Set")

    # ------------------------------------------------------------ handlers
    def _pick_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Choose the shared folder", str(self.model.store.root))
        if path:
            self.model.set_folder(path)

    def _open_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.model.store.root)))

    def _on_port(self) -> None:
        self.model.set_option("port", self.port.value())

    def _on_limit(self) -> None:
        self.model.set_option("max_upload_mb", self.limit.value())

    def _on_flag(self, checked: bool) -> None:
        key = self.sender().property("option")
        self.model.set_option(key, bool(checked))

    def _on_autostart(self, checked: bool) -> None:
        self.model.settings.set("autostart", bool(checked))

    def _set_pin(self) -> None:
        value = self.pin.text()
        if len(value) < MIN_PIN:
            Toast.show_message(self, f"Use at least {MIN_PIN} characters", kind="error")
            return
        self.model.set_pin(value)
        self.pin.clear()

    def _clear_pin(self) -> None:
        self.model.set_pin("")
