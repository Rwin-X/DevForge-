"""Tasks: filterable table and a kanban board over the same data."""
from __future__ import annotations

from datetime import timedelta

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QAction, QColor, QFont, QKeySequence, QShortcut
from PyQt6.QtWidgets import (QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QMenu, QPushButton,
                             QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QButtonGroup)

from ..core.models import PRIORITY_LABELS, STATUS_LABELS, STATUSES, Task
from ..core.parsing import format_due, format_estimate
from ..core.planner import task_score
from . import theme
from .context import Context
from .dialogs import confirm
from .task_dialog import edit_task
from .task_widgets import TaskDropList
from .widgets import EmptyState, SearchField

FILTERS = [("Open", "open"), ("Today", "today"), ("Next 7 days", "week"), ("Overdue", "overdue"),
           ("No date", "nodate"), ("Done", "done"), ("All", "all")]
MAX_ROWS = 500
COLUMNS = ["", "Title", "Priority", "Due", "Project", "Tags", "Est."]


class TasksView(QWidget):
    def __init__(self, ctx: Context, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self._tasks: list[Task] = []
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 16)
        root.setSpacing(12)

        bar = QHBoxLayout()
        bar.setSpacing(10)
        title = QLabel("Tasks")
        title.setObjectName("heading")
        self.search = SearchField("Filter tasks")
        self.search.setFixedWidth(240)
        self.filter = QComboBox()
        for label, key in FILTERS:
            self.filter.addItem(label, key)
        self.project = QComboBox()
        self.list_btn = QPushButton("List")
        self.board_btn = QPushButton("Board")
        group = QButtonGroup(self)
        for b in (self.list_btn, self.board_btn):
            b.setObjectName("segment")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            group.addButton(b)
        group.setExclusive(True)
        self.list_btn.setChecked(True)
        self._group = group
        new_btn = QPushButton("New task")
        new_btn.setObjectName("primary")
        new_btn.clicked.connect(self.new_task)
        bar.addWidget(title)
        bar.addSpacing(8)
        bar.addWidget(self.search)
        bar.addWidget(self.filter)
        bar.addWidget(self.project)
        bar.addStretch(1)
        bar.addWidget(self.list_btn)
        bar.addWidget(self.board_btn)
        bar.addSpacing(8)
        bar.addWidget(new_btn)
        root.addLayout(bar)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        # table page
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        hh = self.table.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for col, width in ((0, 40), (2, 90), (3, 110), (4, 130), (5, 160), (6, 70)):
            hh.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(col, width)
        self.table.cellClicked.connect(self._on_cell_clicked)
        self.table.cellDoubleClicked.connect(self._on_cell_double_clicked)
        self.table.customContextMenuRequested.connect(self._on_menu)
        table_page = QWidget()
        tl = QVBoxLayout(table_page)
        tl.setContentsMargins(0, 0, 0, 0)
        self.empty = EmptyState("check", "No tasks here", "Change the filter or add a task.")
        tl.addWidget(self.table)
        tl.addWidget(self.empty)
        self.stack.addWidget(table_page)

        # board page
        board = QWidget()
        bl = QHBoxLayout(board)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(14)
        self.columns: dict[str, TaskDropList] = {}
        self.column_titles: dict[str, QLabel] = {}
        for status in STATUSES:
            col = QVBoxLayout()
            col.setSpacing(6)
            head = QLabel(STATUS_LABELS[status].upper())
            head.setObjectName("columnTitle")
            lst = TaskDropList(status)
            lst.dropped.connect(self._on_board_drop)
            lst.itemDoubleClicked.connect(self._on_board_double_click)
            col.addWidget(head)
            col.addWidget(lst, 1)
            bl.addLayout(col, 1)
            self.columns[status] = lst
            self.column_titles[status] = head
        self.stack.addWidget(board)

        self.footer = QLabel("")
        self.footer.setObjectName("tertiary")
        root.addWidget(self.footer)

        self.search.textChanged.connect(self.refresh)
        self.filter.currentIndexChanged.connect(self.refresh)
        self.project.currentIndexChanged.connect(self.refresh)
        self.list_btn.clicked.connect(self._on_mode)
        self.board_btn.clicked.connect(self._on_mode)
        QShortcut(QKeySequence(Qt.Key.Key_Delete), self.table, activated=self._delete_selected,
                  context=Qt.ShortcutContext.WidgetShortcut)
        QShortcut(QKeySequence(Qt.Key.Key_Space), self.table, activated=self._toggle_selected,
                  context=Qt.ShortcutContext.WidgetShortcut)
        ctx.bus.tasks_changed.connect(self.refresh)
        self._reload_projects()
        self.refresh()

    # --- data ----------------------------------------------------------------
    def _reload_projects(self) -> None:
        current = self.project.currentData()
        self.project.blockSignals(True)
        self.project.clear()
        self.project.addItem("All projects", None)
        for p in self.ctx.storage.projects():
            self.project.addItem(p, p)
        idx = self.project.findData(current)
        self.project.setCurrentIndex(max(idx, 0))
        self.project.blockSignals(False)

    def _query(self) -> list[Task]:
        db, today = self.ctx.storage, self.ctx.today()
        key = self.filter.currentData()
        kw: dict = {"query": self.search.text(), "project": self.project.currentData()}
        board = self.stack.currentIndex() == 1
        if board and key in ("open", "done", "all"):
            key = "all"  # the board always shows a Done column
        if key == "open":
            kw["include_done"] = False
        elif key == "today":
            kw.update(include_done=False, due_on_or_before=today)
        elif key == "week":
            kw.update(include_done=False, due_between=(today, today + timedelta(days=7)))
        elif key == "overdue":
            kw.update(include_done=False, due_on_or_before=today - timedelta(days=1))
        elif key == "nodate":
            kw.update(include_done=False, no_due=True)
        elif key == "done":
            kw["status"] = "done"
        tasks = db.list_tasks(**kw)
        if board:
            cutoff = today - timedelta(days=14)
            return [t for t in tasks if not t.done or (t.completed_at and t.completed_at.date() >= cutoff)]
        if key == "done":
            tasks.sort(key=lambda t: t.completed_at or t.created_at, reverse=True)
        else:
            tasks.sort(key=lambda t: (t.done, -task_score(t, today), t.id))
        return tasks

    def refresh(self) -> None:
        self._reload_projects()
        today = self.ctx.today()
        tasks = self._query()
        self._tasks = tasks
        total_est = sum(t.estimate_min for t in tasks if not t.done)
        shown = tasks[:MAX_ROWS]
        self.footer.setText(f"{len(tasks)} tasks" + (f"  \u00b7  {format_estimate(total_est)} estimated" if total_est else "")
                            + (f"  \u00b7  showing first {MAX_ROWS}" if len(tasks) > MAX_ROWS else ""))
        if self.stack.currentIndex() == 0:
            self._fill_table(shown, today)
        else:
            for status, lst in self.columns.items():
                col_tasks = [t for t in shown if t.status == status]
                lst.set_tasks(col_tasks, today)
                self.column_titles[status].setText(f"{STATUS_LABELS[status].upper()}  {len(col_tasks)}")

    def _fill_table(self, tasks: list[Task], today) -> None:
        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(tasks))
        prio_color = {3: theme.DANGER, 2: theme.TEXT_PRIMARY, 1: theme.TEXT_SECONDARY, 0: theme.TEXT_TERTIARY}
        for row, t in enumerate(tasks):
            check = QTableWidgetItem("\u2713" if t.done else "\u25cb")
            check.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            check.setForeground(QColor(theme.ACCENT if t.done else theme.TEXT_TERTIARY))
            title = QTableWidgetItem(t.title)
            if t.done:
                f = QFont(title.font())
                f.setStrikeOut(True)
                title.setFont(f)
                title.setForeground(QColor(theme.TEXT_TERTIARY))
            elif t.status == "doing":
                title.setForeground(QColor(theme.ACCENT))
            prio = QTableWidgetItem(PRIORITY_LABELS[t.priority] if t.priority else "")
            prio.setForeground(QColor(prio_color[t.priority]))
            due = QTableWidgetItem(format_due(t.due, today))
            if t.is_overdue(today):
                due.setForeground(QColor(theme.DANGER))
            cells = [check, title, prio, due, QTableWidgetItem(t.project),
                     QTableWidgetItem(" ".join(f"#{x}" for x in t.tags)), QTableWidgetItem(format_estimate(t.estimate_min))]
            for col, cell in enumerate(cells):
                if col in (4, 5, 6) and not t.done:
                    cell.setForeground(QColor(theme.TEXT_SECONDARY))
                cell.setData(Qt.ItemDataRole.UserRole, t.id)
                self.table.setItem(row, col, cell)
        self.table.setUpdatesEnabled(True)
        self.empty.setVisible(not tasks)
        self.table.setVisible(bool(tasks))

    # --- interaction -------------------------------------------------------------
    def new_task(self) -> None:
        edit_task(self.window(), self.ctx)

    def _on_mode(self) -> None:
        self.stack.setCurrentIndex(1 if self.board_btn.isChecked() else 0)
        self.filter.setEnabled(self.stack.currentIndex() == 0)
        self.refresh()

    def _task_at(self, row: int) -> Task | None:
        item = self.table.item(row, 1)
        return self.ctx.storage.get_task(int(item.data(Qt.ItemDataRole.UserRole))) if item else None

    def _on_cell_clicked(self, row: int, col: int) -> None:
        if col == 0:
            self._toggle_row(row)

    def _toggle_row(self, row: int) -> None:
        t = self._task_at(row)
        if t:
            self.ctx.storage.set_status(t.id, "todo" if t.done else "done", self.ctx.today())
            self.ctx.bus.tasks_changed.emit()

    def _toggle_selected(self) -> None:
        row = self.table.currentRow()
        if row >= 0:
            self._toggle_row(row)

    def _on_cell_double_clicked(self, row: int, col: int) -> None:
        if col != 0:
            t = self._task_at(row)
            if t:
                edit_task(self.window(), self.ctx, t)

    def _delete_task(self, t: Task) -> None:
        if confirm(self.window(), "Delete task", f"Delete \"{t.title}\"? This cannot be undone.", ok="Delete", danger=True):
            self.ctx.storage.delete_task(t.id)
            self.ctx.bus.tasks_changed.emit()

    def _delete_selected(self) -> None:
        t = self._task_at(self.table.currentRow())
        if t:
            self._delete_task(t)

    def _on_menu(self, pos) -> None:
        row = self.table.rowAt(pos.y())
        t = self._task_at(row) if row >= 0 else None
        if t is None:
            return
        self.table.selectRow(row)
        menu = QMenu(self)
        acts: dict[QAction, str] = {}
        for label, key in (("Edit", "edit"),
                           ("Mark as to do" if t.status != "todo" else None, "todo"),
                           ("Start working" if t.status != "doing" else None, "doing"),
                           ("Complete" if not t.done else None, "done"),
                           ("Open linked note" if t.note_id else "Create linked note", "note"),
                           ("Delete", "delete")):
            if label:
                acts[menu.addAction(label)] = key
        chosen = acts.get(menu.exec(self.table.viewport().mapToGlobal(pos)))
        if chosen == "edit":
            edit_task(self.window(), self.ctx, t)
        elif chosen in STATUSES:
            self.ctx.storage.set_status(t.id, chosen, self.ctx.today())
            self.ctx.bus.tasks_changed.emit()
        elif chosen == "note":
            self._open_or_create_note(t)
        elif chosen == "delete":
            self._delete_task(t)

    def _open_or_create_note(self, t: Task) -> None:
        db = self.ctx.storage
        note = db.get_note(t.note_id) if t.note_id else None
        if note is None:
            note = db.add_note(t.title, f"# {t.title}\n\n")
            t.note_id = note.id
            db.update_task(t)
            self.ctx.bus.notes_changed.emit()
        self.ctx.bus.open_note.emit(note.id)

    # --- board ---------------------------------------------------------------------
    def _on_board_drop(self, ids: list, status: str) -> None:
        self._pending_drop = (ids, status)
        QTimer.singleShot(0, self._apply_board_drop)  # let the drag finish before rebuilding items

    def _apply_board_drop(self) -> None:
        ids, status = self._pending_drop
        changed = False
        for tid in ids:
            t = self.ctx.storage.get_task(tid)
            if t and t.status != status:
                self.ctx.storage.set_status(tid, status, self.ctx.today())
                changed = True
        if changed:
            self.ctx.bus.tasks_changed.emit()

    def _on_board_double_click(self, item) -> None:
        t = self.ctx.storage.get_task(int(item.data(Qt.ItemDataRole.UserRole)))
        if t:
            edit_task(self.window(), self.ctx, t)
