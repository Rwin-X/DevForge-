"""Text page: encrypt text into a portable token, or decrypt a token back into text."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core.crypto import decrypt_text, encrypt_text
from .common import role, user_message
from .keyfile_row import KeyFileRow
from .passphrase_dialog import PassphraseDialog
from .settings import Settings
from .strength_meter import StrengthMeter
from .widgets import Card, PasswordField, ProgressLine, Toast, copy_secret
from .workers import TaskHandle, run_task


class TextPage(QWidget):
    def __init__(self, settings: Settings, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._job: Optional[TaskHandle] = None
        self._encrypting = True
        self._result_is_secret = False
        self._determinate = False

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)
        root.addWidget(role(QLabel("Encrypt or decrypt text"), "heading"))
        root.addWidget(role(QLabel("Turn text into a portable token that starts with cbx1:, or restore it."), "secondary"))

        input_card = Card()
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("Type text to encrypt, or paste a token to decrypt")
        self.input.setMinimumHeight(72)
        self.input.textChanged.connect(self._refresh)
        input_card.body.addWidget(self.input)
        root.addWidget(input_card, 1)

        secret_card = Card()
        password_row = QHBoxLayout()
        password_row.setSpacing(8)
        self.password = PasswordField("Password")
        self.password.textChanged.connect(self._on_password_changed)
        self.generate_btn = QPushButton("Generate")
        self.generate_btn.setToolTip("Create a random passphrase")
        self.generate_btn.clicked.connect(self._generate)
        password_row.addWidget(self.password, 1)
        password_row.addWidget(self.generate_btn)
        secret_card.body.addLayout(password_row)
        self.confirm_field = PasswordField("Confirm password (needed to encrypt)")
        self.confirm_field.textChanged.connect(self._refresh)
        secret_card.body.addWidget(self.confirm_field)
        self.meter = StrengthMeter()
        secret_card.body.addWidget(self.meter)
        self.keyfile = KeyFileRow(settings)
        self.keyfile.changed.connect(self._refresh)
        secret_card.body.addWidget(self.keyfile)
        self.hint_label = role(QLabel(""), "tertiary")
        self.hint_label.setWordWrap(True)
        secret_card.body.addWidget(self.hint_label)
        root.addWidget(secret_card)

        actions = QHBoxLayout()
        actions.setSpacing(12)
        actions.addStretch(1)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("danger")
        self.cancel_btn.clicked.connect(self._cancel)
        self.cancel_btn.hide()
        self.decrypt_btn = QPushButton("Decrypt")
        self.decrypt_btn.clicked.connect(self._start_decrypt)
        self.encrypt_btn = QPushButton("Encrypt")
        self.encrypt_btn.setObjectName("primary")
        self.encrypt_btn.clicked.connect(self._start_encrypt)
        for button in (self.cancel_btn, self.decrypt_btn, self.encrypt_btn):
            actions.addWidget(button)
        root.addLayout(actions)

        output_card = Card()
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setPlaceholderText("The result appears here")
        self.output.setMinimumHeight(56)
        output_card.body.addWidget(self.output)
        out_actions = QHBoxLayout()
        out_actions.setSpacing(8)
        out_actions.addStretch(1)
        self.copy_btn = QPushButton("Copy")
        self.copy_btn.clicked.connect(self._copy)
        self.clear_btn = QPushButton("Clear all")
        self.clear_btn.clicked.connect(self._clear_all)
        out_actions.addWidget(self.clear_btn)
        out_actions.addWidget(self.copy_btn)
        output_card.body.addLayout(out_actions)
        root.addWidget(output_card, 1)

        self.progress = ProgressLine()
        self.status_label = role(QLabel(""), "tertiary")
        self.status_label.setWordWrap(True)
        root.addWidget(self.progress)
        root.addWidget(self.status_label)
        self._refresh()

    def is_busy(self) -> bool:
        return self._job is not None

    # ------------------------------------------------------------- credentials

    def _generate(self) -> None:
        dialog = PassphraseDialog(self.window())
        if dialog.exec() and dialog.passphrase:
            self.password.setText(dialog.passphrase)
            self.confirm_field.setText(dialog.passphrase)
            Toast.show_message(self.window(), "Passphrase set. Make sure you have saved it.", ms=4000)

    def _on_password_changed(self, text: str) -> None:
        self.meter.set_password(text)
        self._refresh()

    # ------------------------------------------------------------------- state

    def _refresh(self, *_args) -> None:
        busy = self._job is not None
        has_text = bool(self.input.toPlainText().strip())
        password = self.password.text()
        confirm_text = self.confirm_field.text()
        hint = ""
        strong = self.meter.acceptable
        can_encrypt = has_text and strong and confirm_text == password
        if password and not strong:
            hint = "Encrypting needs a stronger password. Try Generate."
        elif confirm_text and confirm_text != password:
            hint = "Passwords do not match (only needed to encrypt)."
        if not busy:
            self.hint_label.setText(hint)
        self.encrypt_btn.setEnabled(can_encrypt and not busy)
        self.decrypt_btn.setEnabled(has_text and bool(password) and not busy)
        self.copy_btn.setEnabled(bool(self.output.toPlainText()))

    def _set_busy(self, busy: bool) -> None:
        for widget in (self.input, self.password, self.confirm_field, self.keyfile, self.clear_btn,
                       self.generate_btn):
            widget.setEnabled(not busy)
        self.cancel_btn.setVisible(busy)
        self.cancel_btn.setEnabled(busy)
        self.encrypt_btn.setVisible(not busy)
        self.decrypt_btn.setVisible(not busy)
        if not busy:
            self.progress.set_indeterminate(False)
            self.progress.set_value(0.0)
        self._refresh()

    def lock(self) -> None:
        """Clear everything that could reveal secrets after inactivity."""
        if self._job is not None:
            return
        had_content = bool(
            self.password.text() or self.confirm_field.text()
            or self.input.toPlainText() or self.output.toPlainText()
        )
        self.password.clear()
        self.confirm_field.clear()
        self.input.clear()
        self.output.clear()
        self._result_is_secret = False
        if had_content:
            self.status_label.setText("Locked after inactivity. Text and passwords were cleared.")
        self._refresh()

    # --------------------------------------------------------------------- job

    def _start_encrypt(self) -> None:
        self._start(True)

    def _start_decrypt(self) -> None:
        self._start(False)

    def _start(self, encrypting: bool) -> None:
        if self._job is not None:
            return
        text = self.input.toPlainText()
        password = self.password.text()
        keyfile = self.keyfile.path()
        self._encrypting = encrypting

        def job(ctx):
            run = encrypt_text if encrypting else decrypt_text
            return run(text, password, keyfile=keyfile, progress=ctx.progress, check=ctx.check)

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
        self.progress.set_indeterminate(True)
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

    def _on_result(self, value: str) -> None:
        self.output.setPlainText(value)
        self._result_is_secret = not self._encrypting
        self.password.clear()
        self.confirm_field.clear()
        self.status_label.setText("Encrypted" if self._encrypting else "Decrypted")
        Toast.show_message(self.window(), "Encrypted" if self._encrypting else "Decrypted")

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

    # ----------------------------------------------------------------- output

    def _copy(self) -> None:
        text = self.output.toPlainText()
        if not text:
            return
        if self._result_is_secret:
            copy_secret(text)
            self.status_label.setText("Copied. The clipboard is cleared in 15 seconds.")
        else:
            QGuiApplication.clipboard().setText(text)
            self.status_label.setText("Copied")

    def _clear_all(self) -> None:
        self.input.clear()
        self.output.clear()
        self._result_is_secret = False
        self.status_label.setText("")
        self._refresh()
