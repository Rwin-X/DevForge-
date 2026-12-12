from __future__ import annotations

from PyQt6.QtCore import QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QDesktopServices
from PyQt6.QtWidgets import (QAbstractItemView, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QListWidget,
                             QPushButton, QSpinBox, QStackedWidget, QTableWidget, QTableWidgetItem,
                             QVBoxLayout, QWidget)

from . import theme
from .dialogs import confirm
from .frameless import FramelessWindow
from .widgets import Card, SidebarNav, StatTile, Toast, Toggle


def button(text, slot, role=""):
    widget = QPushButton(text)
    widget.setObjectName(role)
    widget.clicked.connect(slot)
    return widget


def row(*widgets):
    layout = QHBoxLayout()
    for widget in widgets:
        if widget is None:
            layout.addStretch()
        else:
            layout.addWidget(widget)
    return layout


class MainWindow(FramelessWindow):
    theme_requested = pyqtSignal(str)

    def __init__(self, monitor):
        super().__init__("FileSentry")
        self.monitor = monitor
        self.resize(1000, 640)

        self.nav = SidebarNav()
        self.nav.add_item("monitor", "shield", "Monitor")
        self.nav.add_item("alerts", "alert", "Alerts")
        self.pages = QStackedWidget()
        self.pages.addWidget(self._monitor_page())
        self.pages.addWidget(self._alerts_page())
        content = QWidget()
        layout = QHBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.nav)
        layout.addWidget(self.pages, 1)
        self.body_layout.addWidget(content)
        self.nav.changed.connect(self._navigate)
        self.nav.set_current("monitor")

        monitor.changed.connect(self.refresh)
        monitor.alerts.connect(self._on_alerts)
        monitor.failed.connect(self._on_failed)
        self.refresh()
        self._fill_table()

    def _monitor_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        self.status = QLabel()
        self.status.setObjectName("heading")
        layout.addWidget(self.status)
        self.tiles = [StatTile(t, "0") for t in ("Files in baseline", "Deviations", "Unreadable", "Last scan")]
        layout.addLayout(row(*self.tiles))

        card = Card()
        card.body.addWidget(QLabel("Watched files and folders"))
        self.targets = QListWidget()
        self.targets.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        card.body.addWidget(self.targets)
        card.body.addLayout(row(button("Add files", self._add_files), button("Add folder", self._add_folder),
                                button("Remove", self._remove, "danger"), None))
        layout.addWidget(card, 1)

        self.build = button("Build baseline", self._build)
        self.toggle_run = button("Start", self._toggle_run, "primary")
        interval = QSpinBox(minimum=1, maximum=3600, suffix=" s", value=self.monitor.interval)
        interval.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        interval.setMinimumWidth(80)
        interval.valueChanged.connect(self.monitor.set_interval)
        dark = Toggle(self.monitor.theme == "dark")
        dark.toggled.connect(self._theme)
        layout.addLayout(row(self.build, self.toggle_run, QLabel("Full rescan every"), interval,
                             None, QLabel("Dark theme"), dark))
        self.baseline_label = QLabel()
        self.baseline_label.setObjectName("tertiary")
        layout.addWidget(self.baseline_label)
        return page

    def _alerts_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 16, 16, 16)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Time", "Severity", "Change", "Path", "Detail"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        header = self.table.horizontalHeader()
        for column, width in enumerate((170, 90, 100)):
            self.table.setColumnWidth(column, width)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)
        layout.addLayout(row(button("Clear view", self._clear), button("Open log folder", self._open_log), None))
        return page

    def _navigate(self, key):
        self.pages.setCurrentIndex(0 if key == "monitor" else 1)

    def refresh(self):
        m = self.monitor
        unreadable = sum(c.kind == "unreadable" for c in m.active.values())
        values = (len(m.baseline or {}), len(m.active) - unreadable, unreadable, m.last_scan)
        for tile, value in zip(self.tiles, values):
            tile.set_value(str(value))
        state = "Monitoring" if m.running else "Stopped"
        self.status.setText("Scanning..." if m.busy and not m.running else state)
        self.toggle_run.setText("Stop" if m.running else "Start")
        self.toggle_run.setEnabled(m.baseline is not None)
        self.build.setEnabled(bool(m.targets) and not m.busy)
        self.baseline_label.setText(f"Baseline ID: {m.baseline_id}")
        if [self.targets.item(i).text() for i in range(self.targets.count())] != m.targets:
            self.targets.clear()
            self.targets.addItems(m.targets)

    def _fill_table(self):
        self.table.setRowCount(len(self.monitor.events))
        for r, event in enumerate(self.monitor.events):
            for c, key in enumerate(("time", "severity", "kind", "path", "detail")):
                item = QTableWidgetItem(event[key])
                item.setToolTip(event[key])
                if key == "severity" and event[key] == "critical":
                    item.setForeground(QColor(theme.DANGER))
                self.table.setItem(r, c, item)

    def _on_alerts(self, records):
        self._fill_table()
        Toast.show_message(self, f"{len(records)} new integrity event(s)", kind="error")

    def _on_failed(self, message):
        Toast.show_message(self, message, kind="error", ms=4000)

    def _add(self, paths):
        new = [p for p in paths if p and p not in self.monitor.targets]
        if new:
            self.monitor.set_targets(self.monitor.targets + new)

    def _add_files(self):
        self._add(QFileDialog.getOpenFileNames(self, "Add files")[0])

    def _add_folder(self):
        self._add([QFileDialog.getExistingDirectory(self, "Add folder")])

    def _remove(self):
        gone = {i.text() for i in self.targets.selectedItems()}
        if gone:
            self.monitor.set_targets([t for t in self.monitor.targets if t not in gone])

    def _build(self):
        if self.monitor.baseline is None or confirm(
                self, "Replace baseline", "Current file states will be trusted as correct.",
                ok="Replace", danger=True):
            self.monitor.build_baseline()

    def _toggle_run(self):
        self.monitor.stop() if self.monitor.running else self.monitor.start()

    def _theme(self, dark):
        self.theme_requested.emit("dark" if dark else "light")

    def _clear(self):
        self.monitor.events = []
        self._fill_table()

    def _open_log(self):
        self.monitor.data_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.monitor.data_dir)))
