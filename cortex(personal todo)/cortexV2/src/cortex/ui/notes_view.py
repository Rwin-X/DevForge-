"""Second brain: linked markdown notes with backlinks, tags, search and daily notes."""
from __future__ import annotations

import re

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QFont, QKeySequence, QShortcut, QSyntaxHighlighter, QTextCharFormat
from PyQt6.QtWidgets import (QMenu, QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit,
                             QPushButton, QSplitter, QStackedWidget, QVBoxLayout, QWidget)

from ..core.models import Task
from ..core.parsing import WIKILINK_RE, parse_quick_capture
from ..core.templates import TEMPLATES, render_template
from . import theme
from .context import Context
from .dialogs import confirm
from .icons import IconButton, make_icon
from .quick_switcher import run_switcher
from .widgets import EmptyState, SearchField

SAVE_DELAY_MS = 700


def _fmt(color: str, *, bold=False, italic=False, underline=False) -> QTextCharFormat:
    f = QTextCharFormat()
    f.setForeground(QColor(color))
    if bold:
        f.setFontWeight(QFont.Weight.DemiBold)
    f.setFontItalic(italic)
    f.setFontUnderline(underline)
    return f


class NoteHighlighter(QSyntaxHighlighter):
    def __init__(self, document):
        super().__init__(document)
        self.rules = [
            (re.compile(r"^\s*(?:[-*+]|\d+\.)\s"), _fmt(theme.ACCENT)),
            (re.compile(r"^\s*[-*+]\s\[[ xX]\]"), _fmt(theme.ACCENT, bold=True)),
            (re.compile(r"^>.*$"), _fmt(theme.TEXT_SECONDARY, italic=True)),
            (re.compile(r"\*\*[^*\n]+\*\*"), _fmt(theme.TEXT_PRIMARY, bold=True)),
            (re.compile(r"(?<!\*)\*[^*\n]+\*(?!\*)"), _fmt(theme.TEXT_PRIMARY, italic=True)),
            (re.compile(r"`[^`\n]+`"), _fmt(theme.TEXT_SECONDARY)),
            (re.compile(r"(?<![\w#&/])#[A-Za-z][\w-]*"), _fmt(theme.TEXT_SECONDARY, bold=True)),
            (re.compile(r"^#{1,6}\s.*$"), _fmt(theme.ACCENT, bold=True)),
            (WIKILINK_RE, _fmt(theme.ACCENT, underline=True)),
        ]

    def highlightBlock(self, text: str) -> None:  # noqa: N802
        for rx, fmt in self.rules:
            for m in rx.finditer(text):
                self.setFormat(m.start(), m.end() - m.start(), fmt)


class NoteEditor(QPlainTextEdit):
    """Plain-text markdown editor. Ctrl+click on a [[link]] opens it."""

    link_clicked = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("noteEditor")
        self.setTabStopDistance(28)
        self.setMouseTracking(True)
        self.highlighter = NoteHighlighter(self.document())

    def link_at(self, pos) -> str | None:
        cursor = self.cursorForPosition(pos)
        col = cursor.positionInBlock()
        for m in WIKILINK_RE.finditer(cursor.block().text()):
            if m.start() <= col <= m.end():
                return m.group(1).strip()
        return None

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            target = self.link_at(event.position().toPoint())
            if target:
                self.link_clicked.emit(target)
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        over = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier) and \
            self.link_at(event.position().toPoint()) is not None
        self.viewport().setCursor(Qt.CursorShape.PointingHandCursor if over else Qt.CursorShape.IBeamCursor)
        super().mouseMoveEvent(event)


class NotesView(QWidget):
    note_changed = pyqtSignal(object)  # note id or None

    def __init__(self, ctx: Context, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.current_id: int | None = None
        self._loading = False
        self._dirty = False
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(SAVE_DELAY_MS)
        self._save_timer.timeout.connect(self.flush)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        root.addWidget(splitter)

        # ---- left: browser --------------------------------------------------
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(20, 20, 8, 16)
        ll.setSpacing(8)
        head = QHBoxLayout()
        title = QLabel("Notes")
        title.setObjectName("heading")
        new_btn = IconButton("plus", size=30, icon_size=16, tooltip="New note (Ctrl+Shift+N). Click for templates")
        new_btn.clicked.connect(self._template_menu)
        daily_btn = QPushButton("Today")
        daily_btn.setToolTip("Open today's daily note (Ctrl+D)")
        daily_btn.clicked.connect(self.open_daily)
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(daily_btn)
        head.addWidget(new_btn)
        ll.addLayout(head)
        self.search = SearchField("Search notes")
        self.tag_combo = QComboBox()
        self.list = QListWidget()
        self.list.setSpacing(2)
        ll.addWidget(self.search)
        ll.addWidget(self.tag_combo)
        ll.addWidget(self.list, 1)
        splitter.addWidget(left)

        # ---- center: editor ---------------------------------------------------
        self.center = QStackedWidget()
        self.empty = EmptyState("file", "No note selected", "Pick a note, or press Ctrl+Shift+N to start one.")
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setContentsMargins(16, 20, 16, 12)
        pl.setSpacing(6)
        self.title_edit = QLineEdit()
        self.title_edit.setObjectName("titleEdit")
        self.title_edit.setPlaceholderText("Untitled")
        self.title_edit.editingFinished.connect(self._on_title_edited)
        tools = QHBoxLayout()
        tools.setSpacing(6)
        self.pin_btn = QPushButton("Pin")
        self.pin_btn.clicked.connect(self._toggle_pin)
        link_btn = QPushButton("Insert link")
        link_btn.setToolTip("Link to another note (Ctrl+L)")
        link_btn.clicked.connect(self.insert_link)
        task_btn = QPushButton("Make task")
        task_btn.setToolTip("Turn the selection or current line into a task")
        task_btn.clicked.connect(self.make_task)
        del_btn = IconButton("trash", size=30, icon_size=15, tooltip="Delete note")
        del_btn.clicked.connect(self.delete_current)
        tools.addWidget(self.pin_btn)
        tools.addWidget(link_btn)
        tools.addWidget(task_btn)
        tools.addStretch(1)
        self.status = QLabel("")
        self.status.setObjectName("tertiary")
        tools.addWidget(self.status)
        tools.addWidget(del_btn)
        self.editor = NoteEditor()
        self.editor.setPlaceholderText("Write in markdown. Link notes with [[double brackets]], tag with #tags.")
        self.editor.textChanged.connect(self._on_text_changed)
        self.editor.link_clicked.connect(self.open_title)
        pl.addWidget(self.title_edit)
        pl.addLayout(tools)
        pl.addWidget(self.editor, 1)
        self.center.addWidget(self.empty)
        self.center.addWidget(page)
        splitter.addWidget(self.center)

        # ---- right: connections ------------------------------------------------
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(8, 20, 20, 16)
        rl.setSpacing(6)
        self.tags_label = QLabel("")
        self.tags_label.setObjectName("secondary")
        self.tags_label.setWordWrap(True)
        bl = QLabel("BACKLINKS")
        bl.setObjectName("columnTitle")
        self.backlinks = QListWidget()
        ol = QLabel("LINKS IN THIS NOTE")
        ol.setObjectName("columnTitle")
        self.outgoing = QListWidget()
        tl = QLabel("TAGS")
        tl.setObjectName("columnTitle")
        for w in (tl, self.tags_label, bl, self.backlinks, ol, self.outgoing):
            rl.addWidget(w)
            if w is self.tags_label:
                rl.addSpacing(8)
        rl.setStretchFactor(self.backlinks, 1)
        rl.setStretchFactor(self.outgoing, 1)
        splitter.addWidget(right)
        splitter.setSizes([260, 640, 250])
        splitter.setStretchFactor(1, 1)

        self.search.textChanged.connect(self._refresh_lists)
        self.tag_combo.currentIndexChanged.connect(self._refresh_lists)
        self.list.currentItemChanged.connect(self._on_select)
        self.backlinks.itemClicked.connect(self._on_backlink)
        self.outgoing.itemClicked.connect(self._on_outgoing)
        for seq, slot in (("Ctrl+L", self.insert_link), ("Ctrl+S", self.flush)):
            QShortcut(QKeySequence(seq), self, activated=slot, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        ctx.bus.notes_changed.connect(self._refresh_lists)
        self._pin_icon = make_icon("dot")
        self._refresh_lists()
        self.center.setCurrentWidget(self.empty)

    # ---- list management -------------------------------------------------------------
    def _refresh_lists(self) -> None:
        db = self.ctx.storage
        tag = self.tag_combo.currentData()
        self.tag_combo.blockSignals(True)
        self.tag_combo.clear()
        self.tag_combo.addItem("All tags", None)
        for name, count in db.note_tags():
            self.tag_combo.addItem(f"#{name}  ({count})", name)
        idx = self.tag_combo.findData(tag)
        self.tag_combo.setCurrentIndex(max(idx, 0))
        self.tag_combo.blockSignals(False)

        notes = db.list_notes(query=self.search.text(), tag=self.tag_combo.currentData())
        self.list.blockSignals(True)
        self.list.clear()
        select_row = -1
        for i, n in enumerate(notes):
            item = QListWidgetItem(n.title)
            item.setData(Qt.ItemDataRole.UserRole, n.id)
            if n.pinned:
                item.setIcon(self._pin_icon)
            self.list.addItem(item)
            if n.id == self.current_id:
                select_row = i
        if select_row >= 0:
            self.list.setCurrentRow(select_row)
        self.list.blockSignals(False)
        self._refresh_side()

    def _refresh_side(self) -> None:
        self.backlinks.clear()
        self.outgoing.clear()
        if self.current_id is None:
            self.tags_label.setText("")
            return
        db = self.ctx.storage
        note = db.get_note(self.current_id)
        if note is None:
            return
        self.tags_label.setText("  ".join(f"#{t}" for t in note.tags) or "No tags yet")
        for n in db.backlinks(note.id):
            item = QListWidgetItem(n.title)
            item.setData(Qt.ItemDataRole.UserRole, n.id)
            self.backlinks.addItem(item)
        if self.backlinks.count() == 0:
            self.backlinks.addItem(QListWidgetItem("No notes link here yet"))
            self.backlinks.item(0).setFlags(Qt.ItemFlag.NoItemFlags)
        for target, nid in db.outgoing(note.id):
            item = QListWidgetItem(target if nid else f"{target}  (create)")
            item.setData(Qt.ItemDataRole.UserRole, target)
            self.outgoing.addItem(item)
        if self.outgoing.count() == 0:
            self.outgoing.addItem(QListWidgetItem("No links in this note"))
            self.outgoing.item(0).setFlags(Qt.ItemFlag.NoItemFlags)
        self.pin_btn.setText("Unpin" if note.pinned else "Pin")

    # ---- loading and saving --------------------------------------------------------------
    def _on_select(self, current: QListWidgetItem | None, _prev) -> None:
        if current is None:
            return
        self.flush()
        self._load(int(current.data(Qt.ItemDataRole.UserRole)))

    def _load(self, note_id: int) -> None:
        note = self.ctx.storage.get_note(note_id)
        if note is None:
            return
        self._loading = True
        self.current_id = note.id
        self.title_edit.setText(note.title)
        self.editor.setPlainText(note.body)
        self._loading = False
        self._dirty = False
        self.center.setCurrentIndex(1)
        self._update_status(saved=True)
        self._refresh_side()
        self.note_changed.emit(note.id)

    def _on_text_changed(self) -> None:
        if self._loading or self.current_id is None:
            return
        self._dirty = True
        self._update_status(saved=False)
        self._save_timer.start()

    def _update_status(self, saved: bool) -> None:
        words = len(self.editor.toPlainText().split())
        self.status.setText(f"{words} words  \u00b7  {'saved' if saved else 'editing'}")

    def flush(self) -> None:
        """Write pending edits now. Safe to call at any time."""
        self._save_timer.stop()
        if not self._dirty or self.current_id is None:
            return
        self._dirty = False
        self.ctx.storage.update_note(self.current_id, body=self.editor.toPlainText())
        self._update_status(saved=True)
        self.ctx.bus.notes_changed.emit()

    def _on_title_edited(self) -> None:
        if self._loading or self.current_id is None:
            return
        new = self.title_edit.text().strip() or "Untitled"
        note = self.ctx.storage.get_note(self.current_id)
        if note is None or new == note.title:
            self.title_edit.setText(note.title if note else "")
            return
        self.flush()
        updated = self.ctx.storage.update_note(self.current_id, title=new)
        self.title_edit.setText(updated.title)
        body = self.editor.toPlainText()
        first, _, rest = body.partition("\n")
        if first.strip() == f"# {note.title}":  # keep the heading in step with the title
            self._loading = True
            self.editor.setPlainText(f"# {updated.title}" + (f"\n{rest}" if rest or body.endswith("\n") else ""))
            self._loading = False
            self.ctx.storage.update_note(self.current_id, body=self.editor.toPlainText())
        self.ctx.bus.notes_changed.emit()

    # ---- navigation ---------------------------------------------------------------------------
    def open_note(self, note_id: int) -> None:
        self.flush()
        if self.search.text() or self.tag_combo.currentData():
            self.search.clear()
            self.tag_combo.setCurrentIndex(0)
        self.current_id = None
        self._load(note_id)
        self._refresh_lists()

    def open_title(self, title: str) -> None:
        note = self.ctx.storage.note_by_title(title)
        if note is None:
            self.flush()
            note = self.ctx.storage.add_note(title, f"# {title}\n\n")
            self.ctx.bus.notes_changed.emit()
        self.open_note(note.id)

    def _on_backlink(self, item: QListWidgetItem) -> None:
        nid = item.data(Qt.ItemDataRole.UserRole)
        if nid:
            self.open_note(int(nid))

    def _on_outgoing(self, item: QListWidgetItem) -> None:
        target = item.data(Qt.ItemDataRole.UserRole)
        if target:
            self.open_title(str(target))

    def _template_menu(self) -> None:
        menu = QMenu(self)
        actions = {menu.addAction(name): name for name in TEMPLATES}
        chosen = actions.get(menu.exec(QCursor.pos()))
        if chosen:
            self.new_note(chosen)

    def new_note(self, template: str = "Blank") -> None:
        self.flush()
        body = render_template(template, "Untitled", self.ctx.today()) if template != "Blank" else ""
        note = self.ctx.storage.add_note("Untitled", body)
        self.ctx.bus.notes_changed.emit()
        self.open_note(note.id)
        self.title_edit.setFocus()
        self.title_edit.selectAll()

    def open_daily(self) -> None:
        note = self.ctx.storage.daily_note(self.ctx.today())
        self.ctx.bus.notes_changed.emit()
        self.open_note(note.id)
        self.editor.setFocus()
        self.editor.moveCursor(self.editor.textCursor().MoveOperation.End)

    # ---- actions ----------------------------------------------------------------------------------
    def _toggle_pin(self) -> None:
        if self.current_id is None:
            return
        note = self.ctx.storage.get_note(self.current_id)
        if note:
            self.ctx.storage.update_note(note.id, pinned=not note.pinned)
            self.ctx.bus.notes_changed.emit()

    def insert_link(self) -> None:
        if self.current_id is None:
            return
        choice = run_switcher(self.window(), self.ctx, notes_only=True)
        if not choice:
            return
        kind, payload = choice
        if kind == "new":
            title = str(payload)
            self.ctx.storage.add_note(title, f"# {title}\n\n")
            self.ctx.bus.notes_changed.emit()
        else:
            note = self.ctx.storage.get_note(int(payload))
            title = note.title if note else ""
        if title:
            self.editor.textCursor().insertText(f"[[{title}]]")
            self.editor.setFocus()

    def make_task(self) -> None:
        if self.current_id is None:
            return
        cursor = self.editor.textCursor()
        text = cursor.selectedText().replace("\u2029", " ").strip() or cursor.block().text().strip()
        text = re.sub(r"^(?:[-*+]\s(?:\[[ xX]\]\s)?|\d+\.\s|#{1,6}\s)", "", text).strip()
        if not text:
            self.ctx.notify("Select some text or place the cursor on a line", "error")
            return
        parsed = parse_quick_capture(text, self.ctx.today())
        title = parsed.title or text
        self.ctx.storage.add_task(Task(title=title[:200], priority=parsed.priority, due=parsed.due, tags=parsed.tags,
                                       project=parsed.project, estimate_min=parsed.estimate_min, note_id=self.current_id))
        self.ctx.notify("Task created and linked to this note")
        self.ctx.bus.tasks_changed.emit()

    def delete_current(self) -> None:
        if self.current_id is None:
            return
        note = self.ctx.storage.get_note(self.current_id)
        if note and confirm(self.window(), "Delete note", f"Delete \"{note.title}\"? Links to it will stay in other notes.",
                            ok="Delete", danger=True):
            self._save_timer.stop()
            self._dirty = False
            self.ctx.storage.delete_note(note.id)
            self.current_id = None
            self.center.setCurrentWidget(self.empty)
            self.note_changed.emit(None)
            self.ctx.bus.notes_changed.emit()
