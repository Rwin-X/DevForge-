"""Main window. Snippets autosave when you switch away, search, or close."""
from __future__ import annotations

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizeGrip,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ..core.store import Snippet, Store, default_db_path
from .widgets import TitleBar

ROLE = Qt.ItemDataRole.UserRole


def _label(s: Snippet) -> str:
    return f"{s.title}\n{s.tags}" if s.tags else s.title


class MainWindow(QMainWindow):
    def __init__(self, store: Store | None = None) -> None:
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.store = store or Store(default_db_path())
        self._current: int | None = None
        self._dirty = False
        self._loading = False

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(TitleBar(self, "SnipVault"))
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(16, 16, 16, 8)
        layout.setSpacing(10)
        root.addWidget(body)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setHandleWidth(10)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search title, tags, body (Ctrl+F)")
        self.search.textChanged.connect(self._on_search)
        self.listw = QListWidget()
        self.listw.currentItemChanged.connect(self._on_select)
        lrow = QHBoxLayout()
        for text, slot in (("New", self._new), ("Import", self._import), ("Export", self._export)):
            btn = QPushButton(text)
            btn.clicked.connect(slot)
            lrow.addWidget(btn)
        lv.addWidget(self.search)
        lv.addWidget(self.listw, 1)
        lv.addLayout(lrow)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(8)
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Title")
        self.tags_edit = QLineEdit()
        self.tags_edit.setPlaceholderText("Tags, comma separated")
        self.body = QPlainTextEdit()
        self.body.setPlaceholderText("Snippet")
        for edit in (self.title_edit, self.tags_edit):
            edit.textChanged.connect(self._mark_dirty)
        self.body.textChanged.connect(self._mark_dirty)
        rrow = QHBoxLayout()
        self.save_btn = QPushButton("Save")
        self.save_btn.setObjectName("primaryAction")
        self.save_btn.clicked.connect(self._save)
        self.copy_btn = QPushButton("Copy")
        self.copy_btn.clicked.connect(self._copy)
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.setObjectName("destructiveAction")
        self.delete_btn.clicked.connect(self._delete)
        self.delete_btn.setEnabled(False)
        rrow.addWidget(self.save_btn)
        rrow.addWidget(self.copy_btn)
        rrow.addStretch()
        rrow.addWidget(self.delete_btn)
        rv.addWidget(self.title_edit)
        rv.addWidget(self.tags_edit)
        rv.addWidget(self.body, 1)
        rv.addLayout(rrow)

        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([280, 520])
        layout.addWidget(split, 1)

        bottom = QHBoxLayout()
        self.status = QLabel("")
        self.status.setObjectName("secondaryLabel")
        bottom.addWidget(self.status, 1)
        bottom.addWidget(QSizeGrip(self), 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)
        layout.addLayout(bottom)

        self.setCentralWidget(central)
        self.resize(900, 600)
        for keys, slot in (("Ctrl+S", self._save), ("Ctrl+N", self._new), ("Ctrl+F", self.search.setFocus)):
            QShortcut(QKeySequence(keys), self).activated.connect(slot)
        self._refresh()

    # --- persistence --------------------------------------------------------

    def _write(self) -> Snippet | None:
        """Write the editor contents to the database. Returns the saved snippet."""
        title, tags, text = self.title_edit.text().strip(), self.tags_edit.text(), self.body.toPlainText()
        if self._current is None:
            if not (title or text.strip()):
                self._dirty = False
                return None
            snip = self.store.add(title or "Untitled", tags, text)
        else:
            snip = self.store.update(self._current, title or "Untitled", tags, text)
        self._current, self._dirty = snip.id, False
        return snip

    def _load(self, snip: Snippet | None) -> None:
        self._loading = True
        self._current = snip.id if snip else None
        self.title_edit.setText(snip.title if snip else "")
        self.tags_edit.setText(snip.tags if snip else "")
        self.body.setPlainText(snip.body if snip else "")
        self._dirty = False
        self._loading = False
        self.delete_btn.setEnabled(snip is not None)

    def _refresh(self, select_id: int | None = None) -> None:
        self._loading = True
        self.listw.clear()
        target = None
        for snip in self.store.search(self.search.text()):
            item = QListWidgetItem(_label(snip))
            item.setData(ROLE, snip.id)
            self.listw.addItem(item)
            if snip.id == select_id:
                target = item
        if target is not None:
            self.listw.setCurrentItem(target)
        self._loading = False
        self.status.setText(f"{self.listw.count()} snippet(s)")

    # --- slots --------------------------------------------------------------

    def _mark_dirty(self) -> None:
        if not self._loading:
            self._dirty = True

    def _on_search(self) -> None:
        if self._dirty:
            self._write()
        self._refresh(self._current)

    def _on_select(self, cur: QListWidgetItem | None, prev: QListWidgetItem | None) -> None:
        if self._loading or cur is None:
            return
        created = self._current is None and self._dirty
        if self._dirty:
            snip = self._write()
            if snip and prev is not None and prev.data(ROLE) == snip.id:
                prev.setText(_label(snip))
        self._load(self.store.get(cur.data(ROLE)))
        if created:  # a brand-new snippet was saved but is not in the list yet
            QTimer.singleShot(0, lambda: self._refresh(self._current))

    def _new(self) -> None:
        if self._dirty:
            self._write()
        self._load(None)
        self._refresh()
        self.title_edit.setFocus()

    def _save(self) -> None:
        snip = self._write()
        if snip:
            self._refresh(snip.id)
            self.status.setText(f"Saved. {self.listw.count()} snippet(s)")

    def _copy(self) -> None:
        QApplication.clipboard().setText(self.body.toPlainText())
        self.status.setText("Copied to clipboard.")

    def _delete(self) -> None:
        if self._current is None:
            return
        answer = QMessageBox.question(self, "SnipVault", "Delete this snippet permanently?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.store.delete(self._current)
        self._load(None)
        self._refresh()

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export snippets", "snippets.json", "JSON (*.json)")
        if path:
            self.status.setText(f"Exported {self.store.export_json(path)} snippet(s).")

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import snippets", "", "JSON (*.json)")
        if not path:
            return
        try:
            added = self.store.import_json(path)
        except (OSError, ValueError) as exc:
            self.status.setText(f"Import failed: {exc}")
            return
        self._refresh(self._current)
        self.status.setText(f"Imported {added} new snippet(s).")

    def closeEvent(self, event) -> None:
        if self._dirty:
            self._write()
        self.store.close()
        super().closeEvent(event)
