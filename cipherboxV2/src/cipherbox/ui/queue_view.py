"""A list of items to process, each with its own status and progress line."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from ..core.crypto import Header
from .common import role
from .icons import IconButton
from .widgets import ElidedLabel, ProgressLine


@dataclass(eq=False)
class QueueItem:
    """One file or folder. `state` is ready, running, done or failed."""

    path: Path
    output: Path
    note: str = ""
    ok: bool = True
    header: Optional[Header] = None
    state: str = "ready"
    message: str = ""
    warnings: list = field(default_factory=list)


class QueueRow(QWidget):
    remove_requested = pyqtSignal(object)

    def __init__(self, item: QueueItem, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.item = item
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 8, 8)
        layout.setSpacing(3)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.name_label = ElidedLabel(item.path.name)
        self.remove_btn = IconButton("close", size=24, icon_size=11, tooltip="Remove from the list")
        self.remove_btn.clicked.connect(self._remove)
        top.addWidget(self.name_label, 1)
        top.addWidget(self.remove_btn)
        self.status_label = ElidedLabel("")
        self.status_label.setObjectName("tertiary")
        self.progress = ProgressLine(height=2)
        self.progress.hide()
        layout.addLayout(top)
        layout.addWidget(self.status_label)
        layout.addWidget(self.progress)
        self.setToolTip(str(item.path))
        self.refresh()

    def _remove(self) -> None:
        self.remove_requested.emit(self.item)

    def refresh(self) -> None:
        item = self.item
        text = {
            "ready": item.note,
            "running": item.message,
            "done": item.message or "Done",
            "failed": f"Failed: {item.message}",
        }.get(item.state, item.note)
        self.status_label.setText(text)
        self.status_label.setToolTip(text)
        if item.state != "running":
            self.progress.set_indeterminate(False)
            self.progress.hide()

    def set_indeterminate(self) -> None:
        self.progress.show()
        self.progress.set_indeterminate(True)

    def set_progress(self, fraction: float) -> None:
        self.progress.show()
        self.progress.set_indeterminate(False)
        self.progress.set_value(fraction)


class QueueView(QFrame):
    """Scrollable list of QueueRow widgets."""

    changed = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None, min_height: int = 96):
        super().__init__(parent)
        self.setObjectName("sunken")
        self.setMinimumHeight(min_height)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.viewport().setAutoFillBackground(False)
        holder = QWidget()
        holder.setAutoFillBackground(False)
        self._column = QVBoxLayout(holder)
        self._column.setContentsMargins(0, 0, 0, 0)
        self._column.setSpacing(0)
        self.placeholder = role(QLabel("Drop files or folders here, or use the buttons above."), "tertiary")
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.placeholder.setWordWrap(True)
        self._column.addWidget(self.placeholder, 100)  # fills the empty list; centered text
        self._column.addStretch(1)
        scroll.setWidget(holder)
        outer.addWidget(scroll)
        self._rows: list[QueueRow] = []

    def sizeHint(self) -> QSize:
        # Prefer the minimum height so the page does not demand extra room; it still grows.
        return QSize(super().sizeHint().width(), self.minimumHeight())

    def set_placeholder(self, text: str) -> None:
        self.placeholder.setText(text)

    def items(self) -> list[QueueItem]:
        return [row.item for row in self._rows]

    def row(self, item: QueueItem) -> Optional[QueueRow]:
        for row in self._rows:
            if row.item is item:
                return row
        return None

    def add(self, item: QueueItem) -> QueueRow:
        row = QueueRow(item)
        row.remove_requested.connect(self.remove)
        self._column.insertWidget(self._column.count() - 1, row)
        self._rows.append(row)
        self.placeholder.hide()
        self.changed.emit()
        return row

    def remove(self, item: QueueItem) -> None:
        row = self.row(item)
        if row is None:
            return
        self._rows.remove(row)
        self._column.removeWidget(row)
        row.deleteLater()
        self.placeholder.setVisible(not self._rows)
        self.changed.emit()

    def clear(self) -> None:
        for row in self._rows:
            self._column.removeWidget(row)
            row.deleteLater()
        self._rows.clear()
        self.placeholder.show()
        self.changed.emit()

    def set_locked(self, locked: bool) -> None:
        for row in self._rows:
            row.remove_btn.setEnabled(not locked)
