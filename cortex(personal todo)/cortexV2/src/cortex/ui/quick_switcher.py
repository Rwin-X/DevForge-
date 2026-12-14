"""Ctrl+K palette: search notes and tasks, jump to views, run commands."""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from .context import Context
from .dialogs import Dialog
from .widgets import SearchField

COMMANDS = [
    ("Go to Dashboard", "nav:dashboard"), ("Go to Tasks", "nav:tasks"), ("Go to Planner", "nav:planner"),
    ("Go to Habits", "nav:habits"), ("Go to Notes", "nav:notes"), ("Go to Insights", "nav:insights"), ("Go to Graph", "nav:graph"), ("Go to Settings", "nav:settings"),
    ("New task", "new_task"), ("New note", "new_note"), ("Open today's daily note", "daily"), ("Create weekly review note", "review"),
]
KIND_LABEL = {"note": "NOTE", "task": "TASK", "cmd": "GO", "new": "NEW"}


class _Field(SearchField):
    move = pyqtSignal(int)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Down:
            self.move.emit(1)
        elif event.key() == Qt.Key.Key_Up:
            self.move.emit(-1)
        else:
            super().keyPressEvent(event)


class QuickSwitcher(Dialog):
    def __init__(self, parent, ctx: Context, *, notes_only: bool = False):
        super().__init__(parent, "Pick a note" if notes_only else "Search and commands", width=600)
        self.ctx = ctx
        self.notes_only = notes_only
        self.choice: tuple[str, object] | None = None
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.field = _Field("Search notes and tasks, or type a command" if not notes_only else "Search notes")
        self.list = QListWidget()
        self.list.setMinimumHeight(300)
        lay.addWidget(self.field)
        lay.addWidget(self.list)
        self.add_content(box)
        self.field.textChanged.connect(self._rebuild)
        self.field.move.connect(self._move)
        self.field.returnPressed.connect(self._accept_current)
        self.list.itemActivated.connect(self._accept_item)
        self.list.itemClicked.connect(self._accept_item)
        self._rebuild("")
        self.field.setFocus()

    def _add(self, kind: str, title: str, payload: object) -> None:
        item = QListWidgetItem(f"{KIND_LABEL[kind]:<6}{title}")
        item.setData(Qt.ItemDataRole.UserRole, (kind, payload))
        self.list.addItem(item)

    def _rebuild(self, text: str) -> None:
        self.list.clear()
        q = text.strip()
        db = self.ctx.storage
        if not q:
            if not self.notes_only:
                for label, key in COMMANDS:
                    self._add("cmd", label, key)
            for n in db.list_notes(limit=10):
                self._add("note", n.title, n.id)
        else:
            if not self.notes_only:
                low = q.lower().lstrip(">").strip()
                for label, key in COMMANDS:
                    if low and low in label.lower():
                        self._add("cmd", label, key)
            if not q.startswith(">"):
                kinds = ("note",) if self.notes_only else ("note", "task")
                for h in db.search(q, kinds=kinds, limit=25):
                    self._add(h.kind, h.title, h.ref_id)
                if db.note_by_title(q) is None:
                    self._add("new", f"Create note \"{q}\"", q)
        if self.list.count():
            self.list.setCurrentRow(0)

    def _move(self, delta: int) -> None:
        row = max(0, min(self.list.count() - 1, self.list.currentRow() + delta))
        self.list.setCurrentRow(row)

    def _accept_current(self) -> None:
        item = self.list.currentItem()
        if item:
            self._accept_item(item)

    def _accept_item(self, item: QListWidgetItem) -> None:
        self.choice = item.data(Qt.ItemDataRole.UserRole)
        self.accept()


def run_switcher(parent, ctx: Context, *, notes_only: bool = False) -> tuple[str, object] | None:
    dlg = QuickSwitcher(parent, ctx, notes_only=notes_only)
    dlg.exec()
    return dlg.choice
