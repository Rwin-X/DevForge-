import sys
from pathlib import Path
from urllib.parse import quote, unquote

from PyQt6.QtCore import QSettings, QStandardPaths, Qt, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (QApplication, QFileDialog, QHBoxLayout, QLabel, QListWidget, QPlainTextEdit,
                             QPushButton, QSplitter, QStackedWidget, QTextBrowser, QVBoxLayout, QWidget)

from . import core
from .graph import Graph
from .ui import theme, workers
from .ui.dialogs import confirm, prompt
from .ui.frameless import FramelessWindow
from .ui.widgets import SearchField, SidebarNav, Toast

PAGES = ["notes", "graph"]


def panel(*widgets):
    holder = QWidget()
    box = QVBoxLayout(holder)
    box.setContentsMargins(0, 0, 0, 0)
    for widget in widgets:
        box.addWidget(widget)
    return holder


def button(text, slot):
    widget = QPushButton(text)
    widget.clicked.connect(slot)
    return widget


class MainWindow(FramelessWindow):
    def __init__(self, vault):
        super().__init__("Atlas")
        self.resize(1200, 720)
        self.vault, self.current = vault, None
        self.saver = QTimer(self)
        self.saver.setSingleShot(True)
        self.saver.timeout.connect(self.flush)
        self.search = SearchField("Search text or #tag")
        self.search.textChanged.connect(self.fill)
        self.notes, self.links = QListWidget(), QListWidget()
        self.notes.itemClicked.connect(self.pick)
        self.links.itemClicked.connect(self.pick)
        self.editor, self.preview = QPlainTextEdit(), QTextBrowser()
        self.editor.textChanged.connect(self.changed)
        self.preview.setOpenLinks(False)
        self.preview.anchorClicked.connect(self.follow)
        self.tags = QLabel()
        self.tags.setWordWrap(True)
        self.tags.setTextFormat(Qt.TextFormat.PlainText)
        split = QSplitter()
        split.addWidget(panel(self.search, self.notes, button("New note", self.new), button("Rename", self.rename),
                              button("Delete", self.delete), button("Open folder", self.open_folder)))
        split.addWidget(self.editor)
        split.addWidget(self.preview)
        split.addWidget(panel(QLabel("Linked from"), self.links, QLabel("Tags"), self.tags))
        split.setSizes([220, 380, 380, 180])
        self.graph = Graph()
        self.graph.opened.connect(self.open_from_graph)
        self.stack = QStackedWidget()
        self.stack.addWidget(split)
        self.stack.addWidget(self.graph)
        page = QWidget()
        row = QHBoxLayout(page)
        self.nav = SidebarNav()
        for key, icon in zip(PAGES, ("file", "dot")):
            self.nav.add_item(key, icon, key.title())
        row.addWidget(self.nav)
        row.addWidget(self.stack, 1)
        self.set_content(page)
        self.nav.changed.connect(self.switch)
        self.nav.set_current("notes")
        self.fill()
        self.show_note((self.vault.names() or [None])[0])

    def toast(self, text):
        Toast.show_message(self, str(text), kind="error")

    def changed(self):
        self.saver.start(500)
        self.render()

    def flush(self):
        """Write pending edits. Returns False if they could not be saved."""
        self.saver.stop()
        if self.current and self.editor.document().isModified():
            try:
                self.vault.write(self.current, self.editor.toPlainText())
            except OSError as error:
                self.toast(error)
                return False
            self.editor.document().setModified(False)
        return True

    def show_note(self, name):
        if not self.flush():
            return
        text = ""
        if name:
            try:
                text = self.vault.read(name)
            except (OSError, UnicodeDecodeError) as error:
                self.toast(error)
                name = None
        self.current = name
        self.editor.blockSignals(True)
        self.editor.setPlainText(text)
        self.editor.blockSignals(False)
        self.editor.document().setModified(False)
        self.editor.setEnabled(bool(name))
        self.links.clear()
        if name:
            self.links.addItems(self.vault.backlinks(name))
        self.render()

    def render(self):
        text = self.editor.toPlainText()
        self.preview.setMarkdown(core.LINK.sub(
            lambda m: f"[{(m[2] or '|' + m[1])[1:]}](note:{quote(m[1].strip())})", text))
        self.tags.setText("  ".join(sorted({f"#{t}" for t in core.TAG.findall(text)})))

    def fill(self, *_):
        self.flush()
        self.notes.clear()
        self.notes.addItems(self.vault.search(self.search.text()))

    def pick(self, item):
        self.show_note(item.text())

    def open_note(self, name):
        if not self.flush():
            return
        try:
            name = self.vault.create(name)
        except (OSError, ValueError) as error:
            self.toast(error)
            return
        self.fill()
        self.show_note(name)

    def follow(self, url):
        if url.scheme() == "note":
            self.open_note(unquote(url.toString()[5:]))
        elif url.scheme() in ("http", "https"):
            QDesktopServices.openUrl(url)

    def new(self):
        if name := (prompt(self, "New note", "Name") or "").strip():
            self.open_note(name)

    def rename(self):
        if not (self.current and self.flush()):
            return
        if name := (prompt(self, "Rename note", "New name") or "").strip():
            try:
                name = self.vault.rename(self.current, name)
            except (OSError, ValueError) as error:
                self.toast(error)
                return
            self.current = None
            self.fill()
            self.show_note(name)

    def delete(self):
        if self.current and confirm(self, "Delete note permanently", self.current, ok="Delete", danger=True):
            try:
                self.vault.delete(self.current)
            except OSError as error:
                self.toast(error)
                return
            self.saver.stop()
            self.current = None
            self.fill()
            self.show_note(None)

    def open_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Notes folder")
        if folder and self.flush():
            self.current = None
            self.vault = core.Vault(folder)
            QSettings("Atlas", "Atlas").setValue("folder", folder)
            self.fill()
            self.show_note(None)

    def switch(self, key):
        self.stack.setCurrentIndex(PAGES.index(key))
        if key == "graph" and self.flush():
            names, edges = self.vault.graph()
            workers.run_task(lambda ctx: (names, edges, core.layout(len(names), edges)),
                             on_result=self.draw, owner=self)

    def draw(self, result):
        self.graph.names, self.graph.edges, self.graph.points = result
        self.graph.current = self.current
        self.graph.update()

    def open_from_graph(self, name):
        self.nav.set_current("notes")
        self.switch("notes")
        self.show_note(name)

    def closeEvent(self, event):
        if self.flush():
            super().closeEvent(event)
        else:
            event.ignore()


def main():
    app = QApplication(sys.argv)
    theme.apply_theme(app)
    workers.install(app)
    documents = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    folder = QSettings("Atlas", "Atlas").value("folder", str(Path(documents) / "Atlas"))
    window = MainWindow(core.Vault(folder))
    window.show()
    sys.exit(app.exec())
