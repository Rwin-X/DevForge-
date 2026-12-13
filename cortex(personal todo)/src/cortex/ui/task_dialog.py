"""Create or edit a task."""
from __future__ import annotations

from PyQt6.QtWidgets import QComboBox, QGridLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QWidget

from ..core.models import PRIORITY_LABELS, RECURRENCE_LABELS, RECURRENCES, STATUS_LABELS, STATUSES, Task
from ..core.parsing import ParsedTask, format_estimate, parse_date_word, parse_estimate
from .context import Context
from .dialogs import Dialog, confirm


class TaskDialog(Dialog):
    def __init__(self, parent, ctx: Context, task: Task | None = None, defaults: ParsedTask | None = None):
        existing = task if task and task.id else None
        t = task or Task()
        if defaults and not existing:
            t = Task(title=defaults.title, priority=defaults.priority, due=defaults.due, tags=defaults.tags,
                     project=defaults.project, estimate_min=defaults.estimate_min)
        super().__init__(parent, "Edit task" if existing else "New task", width=540)
        self.ctx = ctx
        self.task = existing
        self.saved: Task | None = None
        self.deleted = False
        self.open_note_id: int | None = None

        form = QWidget()
        grid = QGridLayout(form)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)

        self.title = QLineEdit(t.title)
        self.title.setPlaceholderText("What needs to be done?")
        self.notes = QPlainTextEdit(t.notes)
        self.notes.setPlaceholderText("Details, links, context")
        self.notes.setFixedHeight(84)
        self.status = QComboBox()
        for s in STATUSES:
            self.status.addItem(STATUS_LABELS[s], s)
        self.status.setCurrentIndex(STATUSES.index(t.status))
        self.priority = QComboBox()
        for p in (3, 2, 1, 0):
            self.priority.addItem(PRIORITY_LABELS[p], p)
        self.priority.setCurrentIndex((3, 2, 1, 0).index(t.priority))
        self.project = QComboBox()
        self.project.setEditable(True)
        self.project.addItem("")
        self.project.addItems(ctx.storage.projects())
        self.project.setCurrentText(t.project)
        self.tags = QLineEdit(" ".join(t.tags))
        self.tags.setPlaceholderText("work urgent (space separated)")
        self.due = QLineEdit(t.due.isoformat() if t.due else "")
        self.due.setPlaceholderText("today, tomorrow, fri, +3d, 2026-12-25")
        self.due_hint = QLabel("")
        self.due_hint.setObjectName("tertiary")
        self.estimate = QLineEdit(format_estimate(t.estimate_min).replace(" ", ""))
        self.estimate.setPlaceholderText("30m, 1h, 1h30m")
        self.recurrence = QComboBox()
        for r in RECURRENCES:
            self.recurrence.addItem(RECURRENCE_LABELS[r], r)
        self.recurrence.setCurrentIndex(RECURRENCES.index(t.recurrence))
        self.error = QLabel("")
        self.error.setObjectName("secondary")

        def label(text: str) -> QLabel:
            lab = QLabel(text)
            lab.setObjectName("secondary")
            return lab

        rows = [("Title", self.title), ("Notes", self.notes), ("Status", self.status), ("Priority", self.priority),
                ("Due", self.due), ("", self.due_hint), ("Estimate", self.estimate), ("Repeat", self.recurrence),
                ("Project", self.project), ("Tags", self.tags)]
        for i, (name, widget) in enumerate(rows):
            grid.addWidget(label(name), i, 0)
            grid.addWidget(widget, i, 1)
        grid.setColumnStretch(1, 1)
        self.note_id = t.note_id
        self.note_button = QPushButton()
        self.note_button.clicked.connect(self._on_note_clicked)
        self._refresh_note_button()
        if self.task:
            grid.addWidget(label("Note"), len(rows), 0)
            grid.addWidget(self.note_button, len(rows), 1)
        grid.addWidget(self.error, len(rows) + 1, 1)
        self.add_content(form)

        self.due.textChanged.connect(self._on_due_changed)
        self._on_due_changed(self.due.text())
        if self.task:
            self.add_button("Delete", role="danger", on_click=self._on_delete)
        self.add_button("Cancel", on_click=self.reject)
        self.add_button("Save", role="primary", on_click=self._on_save, default=True)
        self.title.setFocus()

    def _refresh_note_button(self) -> None:
        if self.note_id and self.ctx.storage.get_note(self.note_id):
            self.note_button.setText("Open linked note")
        else:
            self.note_id = None
            self.note_button.setText("Create linked note")

    def _on_note_clicked(self) -> None:
        if not self.note_id:
            title = self.title.text().strip() or "Untitled"
            note = self.ctx.storage.add_note(title, f"# {title}\n\n")
            self.note_id = note.id
            self.ctx.bus.notes_changed.emit()
        self.open_note_id = self.note_id
        self._on_save()

    def _on_due_changed(self, text: str) -> None:
        text = text.strip()
        if not text:
            self.due_hint.setText("No due date")
            return
        d = parse_date_word(text, self.ctx.today())
        self.due_hint.setText(d.strftime("%A, %B %d, %Y") if d else "Not a valid date")

    def _build(self) -> Task | None:
        title = self.title.text().strip()
        if not title:
            self.error.setText("A title is required.")
            self.title.setFocus()
            return None
        due = None
        if self.due.text().strip():
            due = parse_date_word(self.due.text(), self.ctx.today())
            if due is None:
                self.error.setText("The due date is not valid.")
                self.due.setFocus()
                return None
        est_text = self.estimate.text().strip()
        est = parse_estimate(est_text) if est_text else 0
        if est_text and not est:
            self.error.setText("Estimate must look like 30m, 1h or 1h30m.")
            self.estimate.setFocus()
            return None
        tags = [x.lstrip("#") for x in self.tags.text().replace(",", " ").split() if x.lstrip("#")]
        return Task(
            id=self.task.id if self.task else 0, title=title, notes=self.notes.toPlainText().strip(),
            status=self.status.currentData(), priority=self.priority.currentData(),
            project=self.project.currentText().strip(), tags=tags, due=due, estimate_min=est,
            recurrence=self.recurrence.currentData(), note_id=self.note_id,
        )

    def _on_save(self) -> bool:
        task = self._build()
        if task is None:
            self.open_note_id = None
            return False
        if self.task:
            # completion goes through set_status so a repeating task spawns its next occurrence
            completing = task.status == "done" and not self.task.done
            if completing:
                task.status = self.task.status
            self.saved = self.ctx.storage.update_task(task)
            if completing:
                self.saved = self.ctx.storage.set_status(task.id, "done", self.ctx.today())
        else:
            self.saved = self.ctx.storage.add_task(task)
        self.accept()
        return True

    def _on_delete(self) -> None:
        if self.task and confirm(self, "Delete task", f"Delete \"{self.task.title}\"? This cannot be undone.",
                                 ok="Delete", danger=True):
            self.ctx.storage.delete_task(self.task.id)
            self.deleted = True
            self.accept()


def edit_task(parent, ctx: Context, task: Task | None = None, defaults: ParsedTask | None = None) -> bool:
    """Show the dialog. Returns True if anything changed. Emits bus signals itself."""
    dlg = TaskDialog(parent, ctx, task, defaults)
    dlg.exec()
    changed = dlg.saved is not None or dlg.deleted
    if changed:
        ctx.bus.tasks_changed.emit()
    if dlg.open_note_id:
        ctx.bus.open_note.emit(dlg.open_note_id)
    return changed
