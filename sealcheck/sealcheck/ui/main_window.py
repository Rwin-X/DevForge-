"""Main window. Hashing and key derivation run on a worker thread."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

from PyQt6.QtCore import QObject, Qt, QThread, pyqtSignal
from PyQt6.QtGui import QColor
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

from ..core.engine import Cancelled, Report, create_baseline, report_text, verify
from . import style
from .widgets import TitleBar


class JobWorker(QObject):
    """Runs job(progress, cancel) off the UI thread and reports via signals."""

    progress = pyqtSignal(int, int)
    done = pyqtSignal(object)
    cancelled = pyqtSignal()
    failed = pyqtSignal(str)

    def __init__(self, job: Callable) -> None:
        super().__init__()
        self._job = job
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        try:
            result = self._job(self.progress.emit, lambda: self._cancel)
        except Cancelled:
            self.cancelled.emit()
        except Exception as exc:
            self.failed.emit(str(exc))
        else:
            self.done.emit(result)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self._thread: QThread | None = None
        self._worker: JobWorker | None = None
        self._report: Report | None = None
        self._report_root = ""

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(TitleBar(self, "SealCheck"))
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(16, 16, 16, 8)
        layout.setSpacing(12)
        root.addWidget(body)

        row = QHBoxLayout()
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("Folder to protect or verify")
        browse = QPushButton("Browse")
        browse.clicked.connect(self._browse)
        row.addWidget(self.path_edit, 1)
        row.addWidget(browse)
        layout.addLayout(row)

        self.passphrase = QLineEdit()
        self.passphrase.setEchoMode(QLineEdit.EchoMode.Password)
        self.passphrase.setPlaceholderText("Passphrase (optional): authenticates the baseline against tampering")
        layout.addWidget(self.passphrase)

        buttons = QHBoxLayout()
        self.create_btn = QPushButton("Create baseline")
        self.create_btn.setObjectName("primaryAction")
        self.create_btn.clicked.connect(self._create)
        self.verify_btn = QPushButton("Verify against baseline")
        self.verify_btn.clicked.connect(self._verify)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("destructiveAction")
        self.cancel_btn.clicked.connect(self._cancel)
        self.cancel_btn.hide()
        self.export_btn = QPushButton("Export report")
        self.export_btn.setEnabled(False)
        self.export_btn.clicked.connect(self._export)
        for w in (self.create_btn, self.verify_btn, self.cancel_btn):
            buttons.addWidget(w)
        buttons.addStretch()
        buttons.addWidget(self.export_btn)
        layout.addLayout(buttons)

        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        layout.addWidget(self.progress)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Changes since baseline"])
        layout.addWidget(self.tree, 1)

        bottom = QHBoxLayout()
        self.status = QLabel("Create a baseline, then verify it later to detect changes.")
        self.status.setObjectName("secondaryLabel")
        bottom.addWidget(self.status, 1)
        bottom.addWidget(QSizeGrip(self), 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)
        layout.addLayout(bottom)

        self.setCentralWidget(central)
        self.resize(780, 560)

    # --- actions ------------------------------------------------------------

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select folder", self.path_edit.text())
        if folder:
            self.path_edit.setText(folder)

    def _root(self) -> str | None:
        root = self.path_edit.text().strip()
        if os.path.isdir(root):
            return root
        self.status.setText("That folder does not exist.")
        return None

    def _create(self) -> None:
        root = self._root()
        if root is None:
            return
        out, _ = QFileDialog.getSaveFileName(self, "Save baseline", "baseline.sealcheck.json", "JSON (*.json)")
        if not out:
            return
        pw = self.passphrase.text()
        self._start(
            lambda prog, cancel: create_baseline(root, out, pw, prog, cancel),
            lambda n: self.status.setText(f"Baseline saved: {n} files recorded."),
        )

    def _verify(self) -> None:
        root = self._root()
        if root is None:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Open baseline", "", "JSON (*.json)")
        if not path:
            return
        pw = self.passphrase.text()
        self._report_root = root
        self._start(lambda prog, cancel: verify(root, path, pw, prog, cancel), self._show_report)

    def _cancel(self) -> None:
        if self._worker:
            self._worker.cancel()
            self.status.setText("Cancelling...")

    def _export(self) -> None:
        if self._report is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export report", "sealcheck-report.txt", "Text (*.txt)")
        if not path:
            return
        try:
            Path(path).write_text(report_text(self._report, self._report_root), encoding="utf-8")
        except OSError as exc:
            QMessageBox.warning(self, "SealCheck", f"Could not write file:\n{exc}")

    # --- job plumbing -------------------------------------------------------

    def _start(self, job: Callable, on_done: Callable) -> None:
        if self._thread is not None:
            return
        self.tree.clear()
        self._report = None
        self.export_btn.setEnabled(False)
        self._set_busy(True)
        self.progress.setRange(0, 0)
        self.status.setText("Working...")

        thread, worker = QThread(), JobWorker(job)
        self._thread, self._worker = thread, worker
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progress.connect(self._on_progress)
        worker.done.connect(on_done)
        worker.cancelled.connect(lambda: self.status.setText("Cancelled."))
        worker.failed.connect(lambda msg: self.status.setText(f"Error: {msg}"))
        for signal in (worker.done, worker.cancelled, worker.failed):
            signal.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._on_thread_finished)
        thread.start()

    def _on_progress(self, done: int, total: int) -> None:
        self.progress.setRange(0, max(total, 1))
        self.progress.setValue(done)
        self.status.setText(f"Hashing: {done} / {total}")

    def _on_thread_finished(self) -> None:
        self._thread = None
        self._worker = None
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self._set_busy(False)

    def _set_busy(self, busy: bool) -> None:
        self.create_btn.setEnabled(not busy)
        self.verify_btn.setEnabled(not busy)
        self.cancel_btn.setVisible(busy)

    def _show_report(self, report: Report) -> None:
        self._report = report
        self.export_btn.setEnabled(True)
        for label, paths, color in (
            ("Modified", report.modified, style.DANGER),
            ("Removed", report.removed, style.DANGER),
            ("Added", report.added, style.ACCENT),
        ):
            if not paths:
                continue
            top = QTreeWidgetItem([f"{label} ({len(paths)})"])
            top.setForeground(0, QColor(color))
            for path in paths:
                top.addChild(QTreeWidgetItem([path]))
            self.tree.addTopLevelItem(top)
            top.setExpanded(True)
        if report.clean:
            self.status.setText(f"Clean: all {report.unchanged} files match the baseline.")
        else:
            self.status.setText(
                f"{len(report.modified)} modified, {len(report.removed)} removed, "
                f"{len(report.added)} added, {report.unchanged} unchanged."
            )

    def closeEvent(self, event) -> None:
        if self._thread is not None and self._worker is not None:
            self._worker.cancel()
            self._thread.wait(3000)
        super().closeEvent(event)
