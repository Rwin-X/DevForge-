"""Live log of what happens on the hub."""
from __future__ import annotations

from datetime import datetime

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (QAbstractItemView, QFrame, QHeaderView, QStackedLayout, QTableWidget,
                             QTableWidgetItem, QWidget)

from ...core.activity import Event
from ...core.storage import human_size
from .. import theme
from ..icons import IconButton, make_icon
from ..model import AppModel
from ..widgets import EmptyState
from .common import page_header, page_layout

MAX_ROWS = 500
KIND = {
    "start": ("Server started", "play"),
    "stop": ("Server stopped", "stop"),
    "upload": ("Received", "upload"),
    "download": ("Sent", "download"),
    "delete": ("Deleted", "trash"),
    "login_ok": ("Signed in", "check"),
    "login_fail": ("Wrong PIN", "alert"),
    "aborted": ("Interrupted", "alert"),
    "error": ("Error", "alert"),
}


class ActivityView(QWidget):
    def __init__(self, model: AppModel):
        super().__init__()
        self.model = model
        root = page_layout(self)

        head, self.caption = page_header("Activity")
        self.clear_btn = IconButton("trash", tooltip="Clear the list")
        self.clear_btn.clicked.connect(self.clear)
        head.addWidget(self.clear_btn)
        root.addLayout(head)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Time", "Event", "Device", "Details", "Size"])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.setShowGrid(False)
        self.table.setFrameShape(QFrame.Shape.NoFrame)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.setIconSize(QSize(16, 16))
        self.table.setWordWrap(False)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        for col, width in ((0, 90), (1, 150), (2, 140), (4, 100)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(col, width)
        header.setHighlightSections(False)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.table.horizontalHeaderItem(4).setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.empty = EmptyState("refresh", "No activity yet",
                                "Uploads, downloads and sign-ins from other devices show up here as they happen.")
        host = QWidget()
        self.stack = QStackedLayout(host)
        self.stack.addWidget(self.table)
        self.stack.addWidget(self.empty)
        root.addWidget(host, 1)

        for event in model.activity.recent():
            self._add(event)
        model.activity_event.connect(self._add)
        self._sync()

    def _add(self, event: Event) -> None:
        label, icon = KIND.get(event.kind, (event.kind, "info"))
        details = event.name or event.detail
        if event.name and event.detail:
            details += f"   ({event.detail})"
        cells = [datetime.fromtimestamp(event.ts).strftime("%H:%M:%S"), label, event.client or "This computer",
                 details, human_size(event.size) if event.size else ""]
        self.table.insertRow(0)
        for col, value in enumerate(cells):
            item = QTableWidgetItem(value)
            if col == 1:
                item.setIcon(make_icon(icon, 16))
            if col == 4:
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if col in (0, 2):
                item.setForeground(QColor(theme.TEXT_SECONDARY))
            self.table.setItem(0, col, item)
        while self.table.rowCount() > MAX_ROWS:
            self.table.removeRow(self.table.rowCount() - 1)
        self._sync()

    def clear(self) -> None:
        self.table.setRowCount(0)
        self._sync()

    def _sync(self) -> None:
        count = self.table.rowCount()
        self.stack.setCurrentWidget(self.table if count else self.empty)
        self.caption.setText(f"{count} event{'s' if count != 1 else ''}" if count else "Live")
        self.clear_btn.setEnabled(count > 0)
