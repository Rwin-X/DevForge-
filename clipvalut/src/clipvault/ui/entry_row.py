from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

from clipvault.core.classify import ContentKind, classify
from clipvault.core.history import ClipEntry
from clipvault.ui.icons import IconButton
from clipvault.ui.theme import BG_HOVER, TEXT_TERTIARY
from clipvault.ui.widgets import ElidedLabel

_KIND_ICON = {
    ContentKind.URL: "chevron_right",
    ContentKind.EMAIL: "info",
    ContentKind.CODE: "file",
    ContentKind.PATH: "folder",
    ContentKind.MULTILINE: "file",
    ContentKind.TEXT: "dot",
}


class EntryRow(QFrame):
    """One row in the clipboard history list. Emits signals the owning
    window connects to bound methods (never lambdas capturing self, per
    the kit's reference-cycle warning)."""

    copy_clicked = pyqtSignal(str)
    pin_toggled = pyqtSignal(str)
    delete_clicked = pyqtSignal(str)
    label_clicked = pyqtSignal(str)

    def __init__(self, entry: ClipEntry, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("entryRow")
        self._entry_id = entry.id
        self.setStyleSheet(
            "#entryRow { border-radius: 8px; }"
            f"#entryRow:hover {{ background: {BG_HOVER}; }}"
        )

        outer = QHBoxLayout(self)
        outer.setContentsMargins(10, 8, 10, 8)
        outer.setSpacing(10)

        kind = classify(entry.text)
        kind_label = QLabel(_kind_glyph(kind))
        kind_label.setFixedWidth(18)
        kind_label.setStyleSheet(f"color: {TEXT_TERTIARY};")
        outer.addWidget(kind_label)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)

        title_row = QHBoxLayout()
        title_row.setSpacing(6)

        preview = ElidedLabel(entry.label or entry.preview())
        preview.setObjectName("secondary" if not entry.label else "")
        title_row.addWidget(preview, stretch=1)
        text_col.addLayout(title_row)

        meta_text = _format_meta(entry)
        meta = QLabel(meta_text)
        meta.setObjectName("tertiary")
        text_col.addWidget(meta)

        outer.addLayout(text_col, stretch=1)

        if entry.pinned:
            label_btn = IconButton("edit", size=28, icon_size=14, tooltip="Rename")
            label_btn.clicked.connect(self._on_label_clicked)
            outer.addWidget(label_btn)

        self._pin_btn = IconButton(
            "check", size=28, icon_size=14, tooltip="Unpin" if entry.pinned else "Pin",
            checkable=True,
        )
        self._pin_btn.setChecked(entry.pinned)
        self._pin_btn.clicked.connect(self._on_pin_clicked)
        outer.addWidget(self._pin_btn)

        copy_btn = IconButton("copy", size=28, icon_size=14, tooltip="Copy to clipboard")
        copy_btn.clicked.connect(self._on_copy_clicked)
        outer.addWidget(copy_btn)

        delete_btn = IconButton("trash", size=28, icon_size=14, tooltip="Delete", danger=True)
        delete_btn.clicked.connect(self._on_delete_clicked)
        outer.addWidget(delete_btn)

    # Bound methods, not lambdas -- avoids the reference-cycle hazard
    # noted in widgets.py when a per-row button closes over `self`.
    def _on_copy_clicked(self) -> None:
        self.copy_clicked.emit(self._entry_id)

    def _on_pin_clicked(self) -> None:
        self.pin_toggled.emit(self._entry_id)

    def _on_delete_clicked(self) -> None:
        self.delete_clicked.emit(self._entry_id)

    def _on_label_clicked(self) -> None:
        self.label_clicked.emit(self._entry_id)


def _kind_glyph(kind: ContentKind) -> str:
    return {
        ContentKind.URL: "\u2197",
        ContentKind.EMAIL: "@",
        ContentKind.CODE: "\u2039/\u203a",
        ContentKind.PATH: "/",
        ContentKind.MULTILINE: "\u00b6",
        ContentKind.TEXT: "\u2022",
    }[kind]


def _format_meta(entry: ClipEntry) -> str:
    age = _relative_time(entry.created_at)
    if entry.line_count() > 1:
        return f"{age}  \u00b7  {entry.line_count()} lines  \u00b7  {entry.char_count()} chars"
    return f"{age}  \u00b7  {entry.char_count()} chars"


def _relative_time(timestamp: float) -> str:
    import time

    delta = time.time() - timestamp
    if delta < 5:
        return "just now"
    if delta < 60:
        return f"{int(delta)}s ago"
    if delta < 3600:
        return f"{int(delta // 60)}m ago"
    if delta < 86400:
        return f"{int(delta // 3600)}h ago"
    return f"{int(delta // 86400)}d ago"
