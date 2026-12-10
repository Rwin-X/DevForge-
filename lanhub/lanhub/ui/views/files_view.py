"""Shared files: browse, search, copy links, save out, delete."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QItemSelectionModel, QSize, Qt, QUrl
from PyQt6.QtGui import QAction, QColor, QDesktopServices, QKeySequence, QShortcut
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QFileDialog, QFrame, QHBoxLayout,
                             QHeaderView, QMenu, QPushButton, QStackedLayout, QTableWidget,
                             QTableWidgetItem, QVBoxLayout, QWidget)

from ...core.storage import FileEntry, human_size
from .. import dialogs, theme
from ..icons import IconButton, make_icon
from ..model import AppModel
from ..widgets import EmptyState, ElidedLabel, ProgressLine, SearchField, Toast
from .common import page_header, page_layout, text

NAME_ROLE = Qt.ItemDataRole.UserRole + 1
SORT_ROLE = Qt.ItemDataRole.UserRole


class _SortItem(QTableWidgetItem):
    """Sorts by a hidden key (size in bytes, mtime) instead of the displayed text."""

    def __lt__(self, other: QTableWidgetItem) -> bool:
        a, b = self.data(SORT_ROLE), other.data(SORT_ROLE)
        try:
            return a < b
        except TypeError:
            return super().__lt__(other)


class FilesView(QWidget):
    def __init__(self, model: AppModel):
        super().__init__()
        self.model = model
        root = page_layout(self)

        head, self.caption = page_header("Files")
        self.search = SearchField("Search files")
        self.search.setFixedWidth(220)
        self.search.textChanged.connect(self._apply_filter)
        head.addWidget(self.search)
        self.b_add = IconButton("plus", tooltip="Add files (Ctrl+O)")
        self.b_add.clicked.connect(self.add_files)
        self.b_folder = IconButton("folder", tooltip="Open shared folder")
        self.b_folder.clicked.connect(self._open_folder)
        self.b_refresh = IconButton("refresh", tooltip="Refresh")
        self.b_refresh.clicked.connect(self.model.refresh_files)
        for b in (self.b_add, self.b_folder, self.b_refresh):
            head.addWidget(b)
        root.addLayout(head)

        # transfer strip: only visible while the desktop app copies files
        self.job = QWidget()
        job_col = QVBoxLayout(self.job)
        job_col.setContentsMargins(0, 0, 0, 0)
        job_col.setSpacing(6)
        job_row = QHBoxLayout()
        self.job_text = ElidedLabel()
        self.job_text.setObjectName("secondary")
        self.job_cancel = IconButton("close", size=26, tooltip="Cancel")
        self.job_cancel.clicked.connect(self.model.cancel_job)
        job_row.addWidget(self.job_text, 1)
        job_row.addWidget(self.job_cancel)
        self.job_bar = ProgressLine()
        job_col.addLayout(job_row)
        job_col.addWidget(self.job_bar)
        self.job.hide()
        root.addWidget(self.job)

        self.table = self._build_table()
        self.empty = EmptyState("upload", "Nothing shared yet",
                                "Drop files onto this window, or upload from a browser on another device.")
        self.empty.set_action("Add files", self.add_files)
        host = QWidget()
        self.stack = QStackedLayout(host)
        self.stack.addWidget(self.table)
        self.stack.addWidget(self.empty)
        root.addWidget(host, 1)

        self.bar = self._build_selection_bar()
        root.addWidget(self.bar)

        QShortcut(QKeySequence.StandardKey.Delete, self.table, activated=self._delete_selected)
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self.add_files)

        model.files_loaded.connect(self._populate)
        model.job_progress.connect(self._on_job)
        model.job_finished.connect(self._on_job_finished)
        self._populate(model.files)
        model.refresh_files()

    # ------------------------------------------------------------ build
    def _build_table(self) -> QTableWidget:
        table = QTableWidget(0, 3)
        table.setHorizontalHeaderLabels(["Name", "Size", "Modified"])
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(36)
        table.setShowGrid(False)
        table.setFrameShape(QFrame.Shape.NoFrame)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.setIconSize(QSize(16, 16))
        table.setWordWrap(False)
        table.setSortingEnabled(True)
        table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        header.setHighlightSections(False)
        header.setSortIndicatorShown(True)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        table.setColumnWidth(1, 110)
        table.setColumnWidth(2, 170)
        table.horizontalHeaderItem(1).setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        table.sortByColumn(2, Qt.SortOrder.DescendingOrder)
        table.itemSelectionChanged.connect(self._sync_bar)
        table.itemDoubleClicked.connect(self._copy_links)
        table.customContextMenuRequested.connect(self._menu)
        return table

    def _build_selection_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("card")
        row = QHBoxLayout(bar)
        row.setContentsMargins(16, 10, 10, 10)
        row.setSpacing(8)
        self.sel_text = text("", "secondary")
        row.addWidget(self.sel_text, 1)
        self.b_copy = QPushButton("Copy link")
        self.b_copy.clicked.connect(self._copy_links)
        self.b_save = QPushButton("Save as...")
        self.b_save.clicked.connect(self._save_as)
        self.b_delete = QPushButton("Delete")
        self.b_delete.setObjectName("danger")
        self.b_delete.clicked.connect(self._delete_selected)
        for b in (self.b_copy, self.b_save, self.b_delete):
            row.addWidget(b)
        bar.hide()
        return bar

    # ------------------------------------------------------------ data
    def _populate(self, files: list[FileEntry]) -> None:
        table = self.table
        keep = set(self._selected_names())
        column = table.horizontalHeader().sortIndicatorSection()
        order = table.horizontalHeader().sortIndicatorOrder()
        table.setSortingEnabled(False)
        table.setRowCount(len(files))
        for row, f in enumerate(files):
            name = _SortItem(f.name)
            name.setData(SORT_ROLE, f.name.casefold())
            name.setData(NAME_ROLE, f.name)
            name.setIcon(make_icon("file", 16))
            size = _SortItem(human_size(f.size))
            size.setData(SORT_ROLE, f.size)
            size.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            when = _SortItem(datetime.fromtimestamp(f.mtime).strftime("%Y-%m-%d  %H:%M"))
            when.setData(SORT_ROLE, f.mtime)
            when.setForeground(QColor(theme.TEXT_SECONDARY))
            for col, item in enumerate((name, size, when)):
                table.setItem(row, col, item)
            name.setToolTip(f.name)
        table.setSortingEnabled(True)
        table.sortByColumn(column, order)
        if keep:
            sm = table.selectionModel()
            for row in range(table.rowCount()):
                if table.item(row, 0).data(NAME_ROLE) in keep:
                    sm.select(table.model().index(row, 0),
                              QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)
        total = sum(f.size for f in files)
        self.caption.setText(f"{len(files)} file{'s' if len(files) != 1 else ''}  ·  {human_size(total)}"
                             if files else "Empty")
        self.stack.setCurrentWidget(self.table if files else self.empty)
        self._apply_filter(self.search.text())
        self._sync_bar()

    def _selected_names(self) -> list[str]:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        return [self.table.item(r, 0).data(NAME_ROLE) for r in rows]

    def _apply_filter(self, query: str) -> None:
        q = query.strip().casefold()
        for row in range(self.table.rowCount()):
            name = self.table.item(row, 0).data(NAME_ROLE).casefold()
            self.table.setRowHidden(row, bool(q) and q not in name)

    def _sync_bar(self) -> None:
        names = self._selected_names()
        self.bar.setVisible(bool(names))
        if not names:
            return
        sizes = {f.name: f.size for f in self.model.files}
        total = sum(sizes.get(n, 0) for n in names)
        self.sel_text.setText(f"{len(names)} selected  ·  {human_size(total)}")
        self.b_save.setEnabled(len(names) == 1)
        self.b_copy.setText("Copy link" if len(names) == 1 else "Copy links")

    # ------------------------------------------------------------ actions
    def add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Add files to share")
        if paths:
            self.model.import_paths(paths)

    def _open_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.model.store.root)))

    def _copy_links(self, *_args) -> None:
        names = self._selected_names()
        if names:
            QApplication.clipboard().setText("\n".join(self.model.url_for(n) for n in names))
            Toast.show_message(self, "Link copied" if len(names) == 1 else f"{len(names)} links copied")

    def _save_as(self) -> None:
        names = self._selected_names()
        if len(names) != 1:
            return
        dest, _ = QFileDialog.getSaveFileName(self, "Save a copy", str(Path.home() / names[0]))
        if dest:
            self.model.export_file(names[0], dest)

    def _delete_selected(self) -> None:
        names = self._selected_names()
        if not names:
            return
        what = f"“{names[0]}”" if len(names) == 1 else f"{len(names)} files"
        if dialogs.confirm(self, "Delete files", f"Delete {what} from the shared folder? This cannot be undone.",
                           ok="Delete", danger=True):
            self.model.delete_files(names)

    def _menu(self, pos) -> None:
        if not self._selected_names():
            return
        menu = QMenu(self)
        copy = QAction("Copy link", menu)
        copy.triggered.connect(self._copy_links)
        menu.addAction(copy)
        if len(self._selected_names()) == 1:
            save = QAction("Save as...", menu)
            save.triggered.connect(self._save_as)
            menu.addAction(save)
        menu.addSeparator()
        delete = QAction("Delete", menu)
        delete.triggered.connect(self._delete_selected)
        menu.addAction(delete)
        menu.exec(self.table.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------ jobs
    def _on_job(self, fraction: float, label: str) -> None:
        if fraction < 0:
            self.job.hide()
            return
        self.job.show()
        self.job_bar.set_value(fraction)
        self.job_text.setText(f"{label}  ·  {int(fraction * 100)}%" if label else "Working...")

    def _on_job_finished(self, summary: str) -> None:
        Toast.show_message(self, summary)
