"""Encrypt and Decrypt pages. One class serves both modes to avoid duplicated UI code."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PyQt6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core.crypto import (
    KIND_FOLDER,
    MIN_PASSWORD_LENGTH,
    USER_ERROR_NAMES,
    Header,
    decrypt_path,
    default_output_path,
    encrypt_path,
    inspect,
    is_cipherbox_file,
)
from ..core.util import human_size
from .dialogs import confirm
from .keyfile_row import KeyFileRow
from .settings import Settings
from .widgets import Card, ElidedLabel, PasswordField, ProgressLine, Toast
from .workers import TaskHandle, run_task


def role(label: QLabel, name: str) -> QLabel:
    label.setObjectName(name)
    return label


def user_message(raw: str) -> str:
    """Turn 'TypeName: message' from a worker into text for the user."""
    name, sep, rest = raw.partition(": ")
    if sep and name in USER_ERROR_NAMES:
        return rest
    return raw


class CipherPage(QWidget):
    """A source picker, credentials and action row for one direction."""

    def __init__(self, encrypt: bool, settings: Settings, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._encrypt = encrypt
        self._settings = settings
        self._source: Optional[Path] = None
        self._source_ok = False
        self._header: Optional[Header] = None
        self._output: Optional[Path] = None
        self._job: Optional[TaskHandle] = None
        self._determinate = False
        self.setAcceptDrops(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(16)

        title = "Encrypt a file or folder" if encrypt else "Decrypt a file or folder"
        sub = (
            "Protect data with a password. AES-256-GCM with scrypt key derivation."
            if encrypt
            else "Restore a file or folder that was encrypted with CipherBox."
        )
        root.addWidget(role(QLabel(title), "heading"))
        root.addWidget(role(QLabel(sub), "secondary"))

        # Source
        source_card = Card()
        row = QHBoxLayout()
        row.setSpacing(8)
        self.name_label = ElidedLabel("Nothing selected")
        self.browse_btn = QPushButton("File" if encrypt else "Browse")
        self.browse_btn.clicked.connect(self._browse)
        row.addWidget(self.name_label, 1)
        row.addWidget(self.browse_btn)
        self.folder_btn: Optional[QPushButton] = None
        if encrypt:
            self.folder_btn = QPushButton("Folder")
            self.folder_btn.clicked.connect(self._browse_folder)
            row.addWidget(self.folder_btn)
        source_card.body.addLayout(row)
        self.meta_label = role(QLabel("Choose a source or drop it onto this window."), "tertiary")
        source_card.body.addWidget(self.meta_label)
        root.addWidget(source_card)

        # Credentials
        secret_card = Card()
        self.password = PasswordField("Password")
        self.password.textChanged.connect(self._refresh)
        secret_card.body.addWidget(self.password)
        self.confirm_field: Optional[PasswordField] = None
        if encrypt:
            self.confirm_field = PasswordField("Confirm password")
            self.confirm_field.textChanged.connect(self._refresh)
            secret_card.body.addWidget(self.confirm_field)
        self.keyfile = KeyFileRow(settings)
        self.keyfile.changed.connect(self._refresh)
        secret_card.body.addWidget(self.keyfile)
        self.hint_label = role(QLabel(""), "tertiary")
        secret_card.body.addWidget(self.hint_label)
        root.addWidget(secret_card)

        # Output
        out_card = Card()
        out_row = QHBoxLayout()
        out_row.setSpacing(12)
        out_col = QVBoxLayout()
        out_col.setSpacing(4)
        out_col.addWidget(role(QLabel("Output"), "tertiary"))
        self.output_label = ElidedLabel("-")
        out_col.addWidget(self.output_label)
        self.change_btn = QPushButton("Change")
        self.change_btn.clicked.connect(self._choose_output)
        out_row.addLayout(out_col, 1)
        out_row.addWidget(self.change_btn)
        out_card.body.addLayout(out_row)
        root.addWidget(out_card)

        # Actions
        actions = QHBoxLayout()
        actions.setSpacing(12)
        actions.addStretch(1)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("danger")
        self.cancel_btn.clicked.connect(self._cancel)
        self.cancel_btn.hide()
        self.action_btn = QPushButton("Encrypt" if encrypt else "Decrypt")
        self.action_btn.setObjectName("primary")
        self.action_btn.clicked.connect(self._start)
        actions.addWidget(self.cancel_btn)
        actions.addWidget(self.action_btn)
        root.addLayout(actions)

        root.addStretch(1)
        self.progress = ProgressLine()
        self.status_label = role(QLabel(""), "tertiary")
        root.addWidget(self.progress)
        root.addWidget(self.status_label)

        self._refresh()

    # ------------------------------------------------------------------ source

    def set_source(self, path: Path) -> None:
        if self._job is not None:
            return
        try:
            is_dir = path.is_dir()
            size = 0 if is_dir else path.stat().st_size
        except OSError as exc:
            Toast.show_message(self.window(), f"Cannot read: {exc.strerror or exc}", kind="error", ms=5000)
            return
        if is_dir and not self._encrypt:
            Toast.show_message(self.window(), "Select an encrypted file, not a folder.", kind="error", ms=4000)
            return

        self._source = path
        self._source_ok = True
        self._header = None
        if self._encrypt:
            if is_dir:
                note = "Folder  -  its contents are archived and encrypted"
            else:
                note = human_size(size)
                if is_cipherbox_file(path):
                    note += "  -  this file is already encrypted"
        else:
            header = inspect(path)
            self._header = header
            note = human_size(size)
            if header is None:
                note += "  -  not a CipherBox file"
                self._source_ok = False
            else:
                note += "  -  encrypted folder" if header.kind == KIND_FOLDER else "  -  encrypted file"
                if header.needs_keyfile:
                    note += ", requires a key file"

        self.name_label.setText(path.name)
        self.meta_label.setText(note)
        self._output = default_output_path(path, self._encrypt)
        self.output_label.setText(str(self._output))
        self._settings.set("last_dir", str(path.parent))
        self.status_label.setText("")
        self._refresh()

    def _start_dir(self) -> str:
        return str(self._settings.get("last_dir", str(Path.home())))

    def _browse(self) -> None:
        filters = "All files (*)" if self._encrypt else "CipherBox files (*.cbx);;All files (*)"
        chosen, _ = QFileDialog.getOpenFileName(self, "Select a file", self._start_dir(), filters)
        if chosen:
            self.set_source(Path(chosen))

    def _browse_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Select a folder", self._start_dir())
        if chosen:
            self.set_source(Path(chosen))

    def _choose_output(self) -> None:
        if self._output is None:
            return
        chosen, _ = QFileDialog.getSaveFileName(
            self, "Save as", str(self._output), "All files (*)",
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if chosen:
            self._output = Path(chosen)
            self.output_label.setText(chosen)
            self._refresh()

    # ------------------------------------------------------------ drag and drop

    def dragEnterEvent(self, event) -> None:
        urls = event.mimeData().urls()
        if self._job is None and len(urls) == 1 and urls[0].isLocalFile():
            local = Path(urls[0].toLocalFile())
            if local.is_file() or (self._encrypt and local.is_dir()):
                event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        urls = event.mimeData().urls()
        if urls:
            self.set_source(Path(urls[0].toLocalFile()))
            event.acceptProposedAction()

    # ------------------------------------------------------------------- state

    def _refresh(self, *_args) -> None:
        busy = self._job is not None
        password = self.password.text()
        ready = self._source is not None and self._source_ok and self._output is not None
        hint = ""
        if self._encrypt:
            confirm_text = self.confirm_field.text() if self.confirm_field else ""
            if not password:
                ready = False
            elif len(password) < MIN_PASSWORD_LENGTH:
                hint = f"Use at least {MIN_PASSWORD_LENGTH} characters."
                ready = False
            elif confirm_text != password:
                hint = "Passwords do not match." if confirm_text else ""
                ready = False
        else:
            if not password:
                ready = False
            if self._header is not None:
                has_key = self.keyfile.path() is not None
                if self._header.needs_keyfile and not has_key:
                    hint = "This file requires a key file."
                    ready = False
                elif has_key and not self._header.needs_keyfile:
                    hint = "This file does not use a key file. Remove it."
                    ready = False
        if not busy:
            self.hint_label.setText(hint)
        self.action_btn.setEnabled(ready and not busy)

    def _set_busy(self, busy: bool) -> None:
        for widget in (self.browse_btn, self.folder_btn, self.change_btn, self.password,
                       self.confirm_field, self.keyfile):
            if widget is not None:
                widget.setEnabled(not busy)
        self.cancel_btn.setVisible(busy)
        self.cancel_btn.setEnabled(busy)
        self.action_btn.setVisible(not busy)
        if not busy:
            self.progress.set_indeterminate(False)
            self.progress.set_value(0.0)
        self._refresh()

    # --------------------------------------------------------------------- job

    def _start(self) -> None:
        source, dest = self._source, self._output
        if source is None or dest is None or self._job is not None:
            return
        if dest.exists():
            folder_out = (not self._encrypt) and self._header is not None \
                and self._header.kind == KIND_FOLDER
            if folder_out or dest.is_dir():
                Toast.show_message(
                    self.window(), f"{dest.name} already exists. Choose another output.",
                    kind="error", ms=5000,
                )
                return
            if not confirm(
                self.window(), "Replace file?", f"{dest.name} already exists. Replace it?",
                ok="Replace", danger=True,
            ):
                return

        password = self.password.text()
        keyfile = self.keyfile.path()
        encrypt = self._encrypt

        def job(ctx):
            warnings: list[str] = []
            if encrypt:
                encrypt_path(source, dest, password, keyfile=keyfile, overwrite=True,
                             progress=ctx.progress, check=ctx.check, warn=warnings.append)
            else:
                decrypt_path(source, dest, password, keyfile=keyfile, overwrite=True,
                             progress=ctx.progress, check=ctx.check)
            return dest, warnings

        self._determinate = False
        self.hint_label.setText("")
        self.status_label.setText("Deriving key")
        self._job = run_task(
            job,
            on_result=self._on_result,
            on_error=self._on_error,
            on_progress=self._on_progress,
            on_done=self._on_done,
            owner=self,
        )
        self.progress.set_indeterminate(True)  # key derivation has no measurable progress
        self._set_busy(True)

    def _cancel(self) -> None:
        if self._job is not None:
            self._job.cancel()
            self.cancel_btn.setEnabled(False)
            self.status_label.setText("Cancelling")

    def _on_progress(self, fraction: float, message: str) -> None:
        if message == "Deriving key":
            return
        if not self._determinate:
            self._determinate = True
            self.progress.set_indeterminate(False)
        self.progress.set_value(fraction)
        self.status_label.setText(f"{message}  {int(fraction * 100)}%")

    def _on_result(self, value) -> None:
        dest, warnings = value
        self.password.clear()
        if self.confirm_field is not None:
            self.confirm_field.clear()
        text = f"Saved {Path(dest).name}"
        if warnings:
            text += f"  -  {warnings[0]}"
        self.status_label.setText(text)
        Toast.show_message(self.window(), f"Saved {Path(dest).name}")

    def _on_error(self, raw: str) -> None:
        message = user_message(raw)
        self.status_label.setText(f"Failed: {message}")
        Toast.show_message(self.window(), message, kind="error", ms=5000)

    def _on_done(self) -> None:
        was_cancelled = self.status_label.text() == "Cancelling"
        self._job = None
        self._set_busy(False)
        if was_cancelled:
            self.status_label.setText("Cancelled")
