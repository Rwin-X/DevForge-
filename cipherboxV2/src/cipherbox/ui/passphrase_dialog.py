"""Dialog that generates a random multi-word passphrase."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

from ..core.generate import generate_passphrase, passphrase_bits
from .common import role
from .dialogs import Dialog
from .widgets import copy_secret


class PassphraseDialog(Dialog):
    """After accept(), `passphrase` holds the chosen text."""

    def __init__(self, parent: Optional[QWidget]):
        super().__init__(parent, "Generate a passphrase", width=480)
        self.passphrase = ""
        self._current = ""

        self.phrase_label = role(QLabel(""), "mono")
        self.phrase_label.setWordWrap(True)
        self.phrase_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.add_content(self.phrase_label)

        row = QHBoxLayout()
        row.setSpacing(12)
        self.count_box = QComboBox()
        for words in (5, 6, 8, 10):
            self.count_box.addItem(f"{words} words", words)
        self.count_box.setCurrentIndex(1)
        self.count_box.currentIndexChanged.connect(self._regenerate)
        self.bits_label = role(QLabel(""), "tertiary")
        row.addWidget(self.count_box)
        row.addWidget(self.bits_label, 1)
        holder = QWidget()
        holder.setLayout(row)
        self.add_content(holder)

        note = role(QLabel("Save it in a password manager or write it down. It cannot be recovered."), "tertiary")
        note.setWordWrap(True)
        self.add_content(note)

        self.add_button("Cancel", on_click=self.reject)
        self.regenerate_btn = self.add_button("New", on_click=self._regenerate)
        self.copy_btn = self.add_button("Copy", on_click=self._copy)
        self.use_btn = self.add_button("Use this passphrase", role="primary", on_click=self._use, default=True)
        self._regenerate()

    def _regenerate(self, *_args) -> None:
        words = int(self.count_box.currentData())
        self._current = generate_passphrase(words)
        self.phrase_label.setText(self._current)
        self.bits_label.setText(f"about {int(passphrase_bits(words))} bits of randomness")

    def _copy(self) -> None:
        copy_secret(self._current)

    def _use(self) -> None:
        self.passphrase = self._current
        self.accept()
