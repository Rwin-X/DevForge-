from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import (QAbstractItemView, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton,
    QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)
from ..core import analysis
from .frameless import FramelessWindow
from .widgets import StatTile, Toast
from .workers import run_task

KEYS = ["ip", "priority", "attempts", "failed", "users", "z", "cv", "flags"]
HEADS = ["Source", "Priority", "Attempts", "Failed", "Users", "Robust z", "Timing CV", "Findings"]

class Chart(QWidget):
    def __init__(self):
        super().__init__()
        self.data, self.spikes, self.unit = [], [], "hour"
        self.setFixedHeight(120)

    def paintEvent(self, event):
        if not self.data:
            return
        p = QPainter(self)
        top = max(c for _, c in self.data) or 1
        p.setPen(QColor("#888888"))
        p.drawText(0, 12, f"Failures per {self.unit}: {self.data[0][0]} to {self.data[-1][0]}, "
                          f"peak {top} (red = statistical spike)")
        step = self.width() / len(self.data)
        for i, ((_, c), spike) in enumerate(zip(self.data, self.spikes)):
            h = int(95 * c / top)
            p.fillRect(int(i * step), self.height() - h, max(1, int(step) - 1), h,
                       QColor("#e06c6c" if spike else "#5b7f9e"))

class MainWindow(FramelessWindow):
    def __init__(self):
        super().__init__("AuthSight")
        self.resize(1100, 700)
        self.path, self.report, self.busy = None, None, False
        body = QWidget()
        col = QVBoxLayout(body)
        top = QHBoxLayout()
        self.name = QLabel("Open an sshd auth.log or a CSV file")
        self.name.setTextFormat(Qt.TextFormat.PlainText)
        self.burst = QSpinBox()
        self.burst.setRange(3, 1000)
        self.burst.setValue(10)
        for w in (self.button("Open log", self.pick, "primary"), self.name):
            top.addWidget(w)
        top.addStretch()
        for w in (QLabel("Burst: failures in 10 min"), self.burst, self.button("Re-analyze", self.run),
                  self.button("Export CSV", self.export)):
            top.addWidget(w)
        col.addLayout(top)
        tiles = QHBoxLayout()
        self.tiles = [StatTile(t, "0") for t in ("Login events", "Failure rate", "Sources", "Flagged sources")]
        for t in self.tiles:
            tiles.addWidget(t)
        col.addLayout(tiles)
        self.chart = Chart()
        col.addWidget(self.chart)
        self.table = QTableWidget(0, len(KEYS))
        self.table.setHorizontalHeaderLabels(HEADS)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.itemSelectionChanged.connect(self.details)
        col.addWidget(self.table)
        self.info = QLabel("")
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        self.info.setWordWrap(True)
        col.addWidget(self.info)
        self.body_layout.addWidget(body)

    def button(self, text, slot, role=""):
        b = QPushButton(text)
        b.setObjectName(role)
        b.clicked.connect(slot)
        return b

    def pick(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open log")
        if path and not self.busy:
            self.path = path
            self.run()

    def run(self):
        if not self.path or self.busy:
            return
        self.busy = True
        path, burst = self.path, self.burst.value()
        def work(ctx):
            events, skipped = analysis.load(path, ctx.check)
            return path, skipped, analysis.analyze(events, burst)
        run_task(work, on_result=self.show_report, on_error=self.failed, on_done=self.done, owner=self)

    def done(self):
        self.busy = False

    def failed(self, error):
        Toast.show_message(self, str(error))

    def show_report(self, result):
        path, skipped, r = result
        self.report = r
        self.name.setText(f"{path}  ({skipped} unreadable lines)")
        values = (f"{r['events']:,}", f"{r['failed'] / r['events']:.0%}", len(r["sources"]),
                  sum(bool(s["flags"]) for s in r["sources"]))
        for tile, v in zip(self.tiles, values):
            tile.set_value(str(v))
        self.chart.data, self.chart.spikes, self.chart.unit = r["series"], r["spikes"], r["unit"]
        self.chart.update()
        self.table.clearSelection()
        self.table.setRowCount(min(len(r["sources"]), 2000))    # highest priority first
        for i, s in enumerate(r["sources"][:2000]):
            for c, key in enumerate(KEYS):
                item = QTableWidgetItem(str(s[key]))
                if key == "priority" and s[key] != "-":
                    item.setForeground(QColor("#e06c6c" if s[key] == "High" else "#e0a458"))
                self.table.setItem(i, c, item)
        self.info.setText("Select a source to see the targeted user names")

    def details(self):
        row = self.table.currentRow()
        if self.report and 0 <= row < len(self.report["sources"]):
            s = self.report["sources"][row]
            users = ", ".join(f"{u[:40]} ({n})" for u, n in s["top"]) or "none"
            self.info.setText(f"{s['ip']} failed user names: {users}")

    def export(self):
        if not self.report:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export", "findings.csv", "CSV (*.csv)")
        if path:
            try:
                analysis.export_csv(path, self.report["sources"])
            except OSError as exc:
                self.failed(exc)
