"""Main window. Polling runs on a worker thread; the UI only reacts to signals."""
from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QObject, Qt, QThread, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSizeGrip,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.engine import Conn, new_keys, snapshot, summarize, to_csv, to_json
from . import style
from .sparkline import Sparkline
from .widgets import TitleBar

COLUMNS = ["Process", "PID", "Proto", "Local", "Remote", "State", "Note"]
FILTERS = ("All", "Listening", "Exposed")
FRESH_CYCLES = 4  # how many refreshes a new connection stays highlighted


class PollWorker(QObject):
    snapshot = pyqtSignal(list, object)  # connections, set of new keys
    failed = pyqtSignal(str)

    def __init__(self, interval: float = 2.0) -> None:
        super().__init__()
        self._interval = interval
        self._stop = threading.Event()
        self._paused = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def set_paused(self, paused: bool) -> None:
        (self._paused.set if paused else self._paused.clear)()

    def run(self) -> None:
        previous: set | None = None
        while not self._stop.is_set():
            if not self._paused.is_set():
                try:
                    conns = snapshot()
                except Exception as exc:
                    self.failed.emit(str(exc))
                else:
                    fresh = new_keys(previous, conns)
                    previous = {c.key for c in conns}
                    self.snapshot.emit(conns, fresh)
            self._stop.wait(self._interval)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self._conns: list[Conn] = []
        self._fresh: dict[tuple, int] = {}
        self._filter = "All"

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(TitleBar(self, "PortWatch"))
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(16, 16, 16, 8)
        layout.setSpacing(12)
        root.addWidget(body)

        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter by process, address, port or state")
        self.search.textChanged.connect(self._render)
        row.addWidget(self.search, 1)
        group = QButtonGroup(self)
        for name in FILTERS:
            btn = QPushButton(name)
            btn.setCheckable(True)
            btn.setChecked(name == "All")
            group.addButton(btn)
            row.addWidget(btn)
        group.buttonClicked.connect(lambda b: self._set_filter(b.text()))
        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setCheckable(True)
        self.pause_btn.toggled.connect(self._toggle_pause)
        export_btn = QPushButton("Export")
        export_btn.clicked.connect(self._export)
        row.addWidget(self.pause_btn)
        row.addWidget(export_btn)
        layout.addLayout(row)

        self.spark = Sparkline()
        layout.addWidget(self.spark)
        self.stats = QLabel("Waiting for the first snapshot...")
        self.stats.setObjectName("secondaryLabel")
        layout.addWidget(self.stats)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        header.setHighlightSections(False)
        layout.addWidget(self.table, 1)

        bottom = QHBoxLayout()
        self.status = QLabel("Read-only view of this machine's sockets. Red = exposed risky service, green = new.")
        self.status.setObjectName("secondaryLabel")
        bottom.addWidget(self.status, 1)
        bottom.addWidget(QSizeGrip(self), 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)
        layout.addLayout(bottom)

        self.setCentralWidget(central)
        self.resize(980, 640)

        self._thread = QThread()
        self._worker = PollWorker()
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.snapshot.connect(self._on_snapshot)
        self._worker.failed.connect(lambda msg: self.status.setText(f"Error: {msg}"))
        self._thread.start()

    # --- data flow ----------------------------------------------------------

    def _on_snapshot(self, conns: list[Conn], fresh: set) -> None:
        self._fresh = {k: n - 1 for k, n in self._fresh.items() if n > 1}
        self._fresh.update({k: FRESH_CYCLES for k in fresh})
        self._conns = conns
        s = summarize(conns)
        self.spark.push(s["total"])
        self.stats.setText(
            f"{s['total']} sockets   |   {s['listening']} listening   |   "
            f"{s['exposed']} exposed   |   {s['flagged']} flagged"
        )
        self.status.setText(f"Updated {datetime.now():%H:%M:%S}")
        self._render()

    def _visible(self) -> list[Conn]:
        needle = self.search.text().strip().lower()
        out = []
        for c in self._conns:
            if self._filter == "Listening" and c.status != "LISTEN":
                continue
            if self._filter == "Exposed" and not c.exposed:
                continue
            hay = f"{c.process} {c.pid} {c.proto} {c.laddr}:{c.lport} {c.raddr}:{c.rport} {c.status}".lower()
            if needle and needle not in hay:
                continue
            out.append(c)
        return out

    def _render(self) -> None:
        rows = self._visible()
        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(rows))
        for r, c in enumerate(rows):
            note = c.risk or ("exposed" if c.exposed else "")
            cells = (
                c.process or "-",
                str(c.pid or "-"),
                c.proto,
                f"{c.laddr}:{c.lport}",
                f"{c.raddr}:{c.rport}" if c.raddr else "-",
                c.status or "-",
                note,
            )
            color = style.DANGER if c.risk else style.ACCENT if c.key in self._fresh else None
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if color:
                    item.setForeground(QColor(color))
                self.table.setItem(r, col, item)
        self.table.setUpdatesEnabled(True)

    # --- controls -----------------------------------------------------------

    def _set_filter(self, name: str) -> None:
        self._filter = name
        self._render()

    def _toggle_pause(self, paused: bool) -> None:
        self._worker.set_paused(paused)
        self.pause_btn.setText("Resume" if paused else "Pause")

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export snapshot", "connections.csv", "CSV (*.csv);;JSON (*.json)"
        )
        if not path:
            return
        text = to_json(self._conns) if path.lower().endswith(".json") else to_csv(self._conns)
        try:
            Path(path).write_text(text, encoding="utf-8")
        except OSError as exc:
            QMessageBox.warning(self, "PortWatch", f"Could not write file:\n{exc}")

    def closeEvent(self, event) -> None:
        self._worker.stop()
        self._thread.quit()
        self._thread.wait(3000)
        super().closeEvent(event)
