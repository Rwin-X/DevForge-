"""Main window. All scanning runs on a worker thread; the UI only reacts to signals."""
from __future__ import annotations

import os
from collections import defaultdict

from PyQt6.QtCore import QObject, Qt, QThread, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizeGrip,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.engine import Cancelled, DuplicateGroup, delete_files, find_duplicates, human_size
from .widgets import TitleBar

PATH_ROLE = Qt.ItemDataRole.UserRole
SIZE_ROLE = Qt.ItemDataRole.UserRole + 1


class ScanWorker(QObject):
    progress = pyqtSignal(str, int, int)
    done = pyqtSignal(list)
    cancelled = pyqtSignal()
    failed = pyqtSignal(str)

    def __init__(self, root: str) -> None:
        super().__init__()
        self._root = root
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True  # plain flag, polled by the engine between chunks

    def run(self) -> None:
        try:
            groups = find_duplicates(
                self._root,
                progress=self.progress.emit,
                cancel=lambda: self._cancel,
            )
        except Cancelled:
            self.cancelled.emit()
        except Exception as exc:
            self.failed.emit(str(exc))
        else:
            self.done.emit(groups)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self._thread: QThread | None = None
        self._worker: ScanWorker | None = None

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(TitleBar(self, "DupeScan"))

        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(16, 16, 16, 8)
        layout.setSpacing(12)
        root.addWidget(body)

        row = QHBoxLayout()
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("Folder to scan")
        self.path_edit.returnPressed.connect(self._toggle_scan)
        browse = QPushButton("Browse")
        browse.clicked.connect(self._browse)
        self.scan_btn = QPushButton("Scan")
        self.scan_btn.setObjectName("primaryAction")
        self.scan_btn.clicked.connect(self._toggle_scan)
        row.addWidget(self.path_edit, 1)
        row.addWidget(browse)
        row.addWidget(self.scan_btn)
        layout.addLayout(row)

        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        layout.addWidget(self.progress)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["File", "Size"])
        self.tree.setSelectionMode(QTreeWidget.SelectionMode.ExtendedSelection)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, self.tree.header().ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, self.tree.header().ResizeMode.ResizeToContents)
        self.tree.itemDoubleClicked.connect(self._open_folder)
        layout.addWidget(self.tree, 1)

        bottom = QHBoxLayout()
        self.status = QLabel("Choose a folder and press Scan.")
        self.status.setObjectName("secondaryLabel")
        self.delete_btn = QPushButton("Delete selected")
        self.delete_btn.setObjectName("destructiveAction")
        self.delete_btn.setEnabled(False)
        self.delete_btn.clicked.connect(self._delete_selected)
        self.tree.itemSelectionChanged.connect(self._sync_delete_button)
        bottom.addWidget(self.status, 1)
        bottom.addWidget(self.delete_btn)
        bottom.addWidget(QSizeGrip(self), 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)
        layout.addLayout(bottom)

        self.setCentralWidget(central)
        self.resize(820, 560)

    # --- scanning ---------------------------------------------------------

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select folder", self.path_edit.text())
        if folder:
            self.path_edit.setText(folder)

    def _toggle_scan(self) -> None:
        if self._thread is not None:
            if self._worker:
                self._worker.cancel()
            self.status.setText("Cancelling...")
            return
        root = self.path_edit.text().strip()
        if not os.path.isdir(root):
            self.status.setText("That folder does not exist.")
            return

        self.tree.clear()
        self.scan_btn.setText("Cancel")
        self.progress.setRange(0, 0)
        self.status.setText("Starting...")

        self._thread = QThread()
        self._worker = ScanWorker(root)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._on_progress)
        self._worker.done.connect(self._on_done)
        self._worker.cancelled.connect(lambda: self._finish("Scan cancelled."))
        self._worker.failed.connect(lambda msg: self._finish(f"Error: {msg}"))
        for signal in (self._worker.done, self._worker.cancelled, self._worker.failed):
            signal.connect(self._thread.quit)
        self._thread.finished.connect(self._worker.deleteLater)
        self._thread.finished.connect(self._thread.deleteLater)
        self._thread.finished.connect(self._on_thread_finished)
        self._thread.start()

    def _on_progress(self, stage: str, done: int, total: int) -> None:
        if total == 0:
            self.progress.setRange(0, 0)
            self.status.setText(f"{stage}: {done} files")
        else:
            self.progress.setRange(0, total)
            self.progress.setValue(done)
            self.status.setText(f"{stage}: {done} / {total}")

    def _on_done(self, groups: list[DuplicateGroup]) -> None:
        for group in groups:
            top = QTreeWidgetItem([f"{len(group.paths)} copies  ({group.digest[:8]})", human_size(group.size)])
            top.setData(0, SIZE_ROLE, group.size)
            top.setFlags(top.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            for path in group.paths:
                child = QTreeWidgetItem([path, ""])
                child.setData(0, PATH_ROLE, path)
                top.addChild(child)
            self.tree.addTopLevelItem(top)
            top.setExpanded(len(groups) <= 200)
        self._finish(None)

    def _finish(self, message: str | None) -> None:
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        if message is not None:
            self.status.setText(message)
        else:
            self._update_summary()

    def _on_thread_finished(self) -> None:
        self._thread = None
        self._worker = None
        self.scan_btn.setText("Scan")

    # --- results ----------------------------------------------------------

    def _update_summary(self) -> None:
        wasted = 0
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            wasted += top.data(0, SIZE_ROLE) * (top.childCount() - 1)
        n = self.tree.topLevelItemCount()
        self.status.setText(
            f"{n} duplicate group(s), {human_size(wasted)} reclaimable." if n else "No duplicates found."
        )

    def _selected_files(self) -> list[QTreeWidgetItem]:
        return [i for i in self.tree.selectedItems() if i.parent() is not None]

    def _sync_delete_button(self) -> None:
        self.delete_btn.setEnabled(bool(self._selected_files()))

    def _open_folder(self, item: QTreeWidgetItem) -> None:
        path = item.data(0, PATH_ROLE)
        if path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))

    def _delete_selected(self) -> None:
        items = self._selected_files()
        by_group: dict[QTreeWidgetItem, list[QTreeWidgetItem]] = defaultdict(list)
        for item in items:
            by_group[item.parent()].append(item)
        if any(len(sel) >= group.childCount() for group, sel in by_group.items()):
            QMessageBox.warning(self, "DupeScan", "Keep at least one copy in every group.")
            return
        answer = QMessageBox.question(
            self, "DupeScan", f"Permanently delete {len(items)} file(s)? This cannot be undone."
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        deleted, errors = delete_files([i.data(0, PATH_ROLE) for i in items])
        gone = set(deleted)
        for group, selected in by_group.items():
            for item in selected:
                if item.data(0, PATH_ROLE) in gone:
                    group.removeChild(item)
            if group.childCount() < 2:
                self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(group))
        self._update_summary()
        if errors:
            QMessageBox.warning(self, "DupeScan", "Some files could not be deleted:\n" + "\n".join(errors[:10]))

    def closeEvent(self, event) -> None:
        if self._thread is not None and self._worker is not None:
            self._worker.cancel()
            self._thread.wait(3000)
        super().closeEvent(event)
