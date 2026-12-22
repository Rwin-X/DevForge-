import time
from collections import Counter
from pathlib import Path
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (QAbstractItemView, QComboBox, QFileDialog, QHBoxLayout, QHeaderView,
    QLabel, QPlainTextEdit, QPushButton, QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)
from ..core import engine, files
from .dialogs import confirm, prompt
from .frameless import FramelessWindow
from .widgets import Card, SearchField, SidebarNav, StatTile, Toast, Toggle
from .workers import run_task

def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024

def button(text, slot, role=""):
    b = QPushButton(text)
    b.setObjectName(role)
    b.clicked.connect(slot)
    return b

def table(headers):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    t.verticalHeader().hide()
    return t

def bar(*widgets):
    row = QHBoxLayout()
    for w in widgets:
        row.addStretch() if w is None else row.addWidget(w)
    return row

class SizeItem(QTableWidgetItem):
    def __init__(self, size):
        super().__init__(human(size))
        self.size = size
    def __lt__(self, other):
        return self.size < other.size

class MainWindow(FramelessWindow):
    LIMIT = 3000

    def __init__(self):
        super().__init__("AutoFlow")
        self.resize(1040, 660)
        source, rules = engine.load_config()
        self.root = source if source and Path(source).is_dir() else ""
        self.entries, self.dupes, self.busy = [], None, False

        self.nav = SidebarNav()
        self.stack = QStackedWidget()
        for key, icon, text, page in (("dash", "info", "Dashboard", self.dashboard()),
                ("files", "file", "Files", self.files_page()),
                ("rules", "settings", "Rules", self.rules_page(rules)),
                ("log", "menu", "Activity", self.log_page())):
            self.nav.add_item(key, icon, text)
            self.stack.addWidget(page)
        self.nav.changed.connect(self.show_page)
        self.nav.set_current("dash")

        self.folder = QLabel(self.root or "No folder opened")
        self.folder.setObjectName("secondary")
        self.recursive = Toggle()
        self.recursive.toggled.connect(self.refresh)
        right = QVBoxLayout()
        right.setContentsMargins(16, 12, 16, 16)
        right.addLayout(bar(button("Open folder", self.open_folder, "primary"), self.folder, None,
                            QLabel("Subfolders"), self.recursive, button("Refresh", self.refresh),
                            button("Undo", self.undo)))
        right.addWidget(self.stack)
        body = QWidget()
        layout = QHBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.nav)
        layout.addLayout(right)
        self.body_layout.addWidget(body)
        self.timer = QTimer(self, interval=30000)
        self.timer.timeout.connect(self.run_rules_quietly)
        self.setAcceptDrops(True)
        if self.root:
            self.refresh()

    def dragEnterEvent(self, event):
        if any(Path(u.toLocalFile()).is_dir() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        folders = [u.toLocalFile() for u in event.mimeData().urls() if Path(u.toLocalFile()).is_dir()]
        if folders:
            self.set_root(folders[0])

    # pages
    def dashboard(self):
        page = QWidget()
        col = QVBoxLayout(page)
        self.tiles = [StatTile(c, "0") for c in ("Files", "Total size", "Types", "Older than 90 days")]
        col.addLayout(bar(*self.tiles))
        self.cats = table(["Category", "Files", "Size"])
        self.big = table(["Largest files", "Size"])
        row = QHBoxLayout()
        col.addLayout(row)
        for t in (self.cats, self.big):
            t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            card = Card()
            card.body.addWidget(t)
            row.addWidget(card)
        return page

    def files_page(self):
        page = QWidget()
        col = QVBoxLayout(page)
        self.search = SearchField("Search name")
        self.search.textChanged.connect(self.fill)
        self.types = QComboBox()
        self.types.currentTextChanged.connect(self.fill)
        col.addLayout(bar(self.search, self.types, button("Find duplicates", self.find_dupes),
                          button("Show all", self.show_all)))
        self.list = table(["Name", "Type", "Size"])
        self.list.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.list.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        col.addWidget(self.list)
        self.target = QComboBox()
        self.target.addItems(files.TARGETS)
        col.addLayout(bar(button("Select all", self.list.selectAll), None, QLabel("Convert to"),
                          self.target, button("Convert", self.do_convert, "primary")))
        col.addLayout(bar(None, button("Change extension", self.do_extension), button("Rename", self.do_rename),
                          button("Organize", self.do_organize), button("Zip", self.do_zip),
                          button("Trash", self.do_trash, "danger")))
        return page

    def rules_page(self, rules):
        page = QWidget()
        col = QVBoxLayout(page)
        self.rules = table(["Pattern", "Action", "Target", "Older (days)", "Min MB"])
        for r in rules:
            self.add_rule(r)
        col.addWidget(self.rules)
        self.watch = Toggle()
        self.watch.toggled.connect(self.toggle_watch)
        col.addLayout(bar(button("Add", self.add_rule), button("Remove", self.remove_rule), None,
                          QLabel("Watch (30 s)"), self.watch, button("Preview", self.preview_rules),
                          button("Run rules", self.run_rules, "primary")))
        return page

    def log_page(self):
        self.log = QPlainTextEdit(readOnly=True)
        self.log.setMaximumBlockCount(2000)
        return self.log

    def show_page(self, key):
        self.stack.setCurrentIndex(["dash", "files", "rules", "log"].index(key))

    # data
    def open_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Open folder", self.root)
        if folder:
            self.set_root(folder)

    def set_root(self, folder):
        if self.busy or self.watch.isChecked():
            return self.toast("Wait, or turn Watch off first")
        if folder:
            self.root = folder
            self.folder.setText(folder)
            self.refresh()

    def refresh(self):
        if self.root:
            root, rec = self.root, self.recursive.isChecked()
            run_task(lambda ctx: files.scan(root, rec), on_result=self.loaded, on_error=self.failed, owner=self)

    def loaded(self, entries):
        self.entries, self.dupes = entries, None
        stats = {}
        for p, size, _ in entries:
            s = stats.setdefault(files.category(p), Counter())
            s.update(n=1, size=size)
        old = sum(time.time() - m > 90 * 86400 for _, _, m in entries)
        for tile, value in zip(self.tiles, (len(entries), human(sum(e[1] for e in entries)),
                                            len({files.ext(e[0]) for e in entries}), old)):
            tile.set_value(str(value))
        self.put(self.cats, [(c, str(s["n"]), human(s["size"])) for c, s in sorted(stats.items())])
        self.put(self.big, [(p.name, human(z)) for p, z, _ in sorted(entries, key=lambda e: -e[1])[:8]])
        self.types.blockSignals(True)
        current = self.types.currentText()
        self.types.clear()
        self.types.addItems(["All types"] + sorted({files.ext(e[0]) for e in entries} - {""}))
        self.types.setCurrentText(current)
        self.types.blockSignals(False)
        self.fill()

    def put(self, t, rows):
        t.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                t.setItem(r, c, QTableWidgetItem(value))

    def fill(self):
        query, kind = self.search.text().lower(), self.types.currentText()
        rows = [e for e in self.entries if query in e[0].name.lower()
                and kind in ("All types", "", files.ext(e[0]))
                and (self.dupes is None or e[0] in self.dupes)]
        if len(rows) > self.LIMIT:
            self.toast(f"Showing first {self.LIMIT} of {len(rows)}; use search or type filter")
        rows = rows[:self.LIMIT]
        self.list.clearSelection()
        self.list.setSortingEnabled(False)
        self.list.setRowCount(len(rows))
        for r, (p, size, _) in enumerate(rows):
            name = QTableWidgetItem(str(p.relative_to(self.root)))
            name.setData(Qt.ItemDataRole.UserRole, str(p))
            self.list.setItem(r, 0, name)
            self.list.setItem(r, 1, QTableWidgetItem(files.ext(p)))
            self.list.setItem(r, 2, SizeItem(size))
        self.list.setSortingEnabled(True)

    def find_dupes(self):
        entries = list(self.entries)
        run_task(lambda ctx: files.duplicates(entries, ctx.check), on_result=self.got_dupes,
                 on_error=self.failed, owner=self)

    def got_dupes(self, found):
        self.dupes = found
        self.fill()
        self.toast(f"{len(found)} extra copies")

    def show_all(self):
        self.dupes = None
        self.fill()

    # jobs: one file-changing job at a time
    def job(self, work):
        if self.busy:
            return self.toast("Another job is running")
        self.busy = True
        run_task(work, on_result=self.report, on_error=self.failed, on_done=self.finished, owner=self)

    def report(self, lines):
        if lines:
            self.log.appendPlainText("\n".join(lines))
            bad = sum(x.startswith(("FAIL", "ERROR")) for x in lines)
            self.toast(f"{len(lines) - bad} done, {bad} failed (see Activity)")

    def finished(self):
        self.busy = False
        self.refresh()

    def failed(self, error):
        self.log.appendPlainText(f"ERROR {error}")
        self.toast("Failed, see Activity")

    def toast(self, text):
        Toast.show_message(self, text)

    def selected(self):
        paths = [Path(i.data(Qt.ItemDataRole.UserRole)) for i in self.list.selectedItems() if i.column() == 0]
        if not paths:
            self.toast("Select files first")
        return paths

    def act(self, action, paths, arg=""):
        root = self.root
        self.job(lambda ctx: files.apply(action, paths, root, arg, ctx.check))

    def do_convert(self):
        if paths := self.selected():
            self.act("convert", paths, self.target.currentText())

    def do_extension(self):
        if paths := self.selected():
            new = prompt(self, "Change extension", "New extension (renames only, content is unchanged)")
            if new and new.strip(". "):
                self.act("extension", paths, new)

    def do_rename(self):
        if paths := self.selected():
            tpl = prompt(self, "Batch rename", "Template: {name} {n} {date} {ext}", "{date}_{name}{ext}")
            if tpl:
                self.act("rename", paths, tpl)

    def do_organize(self):
        if paths := self.selected():
            if confirm(self, "Organize", f"Move {len(paths)} files into category folders?"):
                self.act("organize", paths)

    def do_zip(self):
        if paths := self.selected():
            self.act("zip", paths)

    def do_trash(self):
        if paths := self.selected():
            if confirm(self, "Trash", f"Move {len(paths)} files to .autoflow_trash?", danger=True):
                self.act("trash", paths)

    def undo(self):
        self.job(lambda ctx: engine.undo())

    # rules
    def add_rule(self, rule=None):
        rule = rule if isinstance(rule, engine.Rule) else engine.Rule()
        r = self.rules.rowCount()
        self.rules.insertRow(r)
        combo = QComboBox()
        combo.addItems(engine.ACTIONS)
        combo.setCurrentText(rule.action)
        self.rules.setCellWidget(r, 1, combo)
        for c, v in ((0, rule.pattern), (2, rule.target), (3, rule.older_days), (4, rule.min_mb)):
            self.rules.setItem(r, c, QTableWidgetItem(str(v)))

    def remove_rule(self):
        self.rules.removeRow(self.rules.currentRow())

    def config(self):
        self.rules.setCurrentItem(None)
        def text(r, c):
            return self.rules.item(r, c).text().strip()
        try:
            rules = [engine.Rule(text(r, 0), self.rules.cellWidget(r, 1).currentText(), text(r, 2),
                                 float(text(r, 3) or 0), float(text(r, 4) or 0))
                     for r in range(self.rules.rowCount())]
            engine.save_config(self.root, rules)
        except (ValueError, OSError) as exc:
            return self.failed(exc)
        return self.root, rules

    def preview_rules(self):
        if cfg := self.config():
            self.job(lambda ctx: [f"PLAN  {r.action}: {f.name} -> {d or r.target}"
                                  for f, r, d in engine.plan(*cfg)] or ["Nothing matches"])
            self.nav.set_current("log")

    def run_rules(self):
        if cfg := self.config():
            self.job(lambda ctx: engine.execute(*cfg))

    def toggle_watch(self, on):
        self.watched = self.config() if on else None
        if on and not self.watched:
            return self.watch.setChecked(False)
        self.rules.setEnabled(not on)
        if self.watched:
            self.timer.start()
        else:
            self.timer.stop()

    def run_rules_quietly(self):
        if not self.busy and self.watched:
            cfg = self.watched
            self.job(lambda ctx: engine.execute(*cfg, settle=5))

    def closeEvent(self, event):
        if self.busy:
            self.toast("A job is still running")
            return event.ignore()
        self.timer.stop()
        self.config()
        super().closeEvent(event)
