"""Console, event list, live tables and findings."""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import (QComboBox, QHBoxLayout, QHeaderView, QLineEdit, QListWidget, QListWidgetItem,
                             QPlainTextEdit, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from ..core.engine import Sim, tables_at
from . import theme

TABLES = ("Routing", "ARP", "MAC address", "NAT", "DHCP leases")
SEVERITY_COLOR = {"error": theme.DANGER, "warning": theme.WARNING, "info": theme.TEXT_SECONDARY}


class BottomPanel(QTabWidget):
    command = pyqtSignal(str, str)  # device id, command line
    event_selected = pyqtSignal(int)
    finding_selected = pyqtSignal(object)

    def __init__(self, document):
        super().__init__()
        self.document = document
        self.tables: dict = {}
        self._events: list = []
        self._findings: list = []
        self._names: list = []

        console, layout = self._page()
        head = QHBoxLayout()
        self.device = QComboBox()
        self.device.setFixedWidth(150)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Type a command, for example: ping PC2   (help lists all)")
        self.input.returnPressed.connect(self._submit)
        head.addWidget(self.device)
        head.addWidget(self.input, 1)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setMaximumBlockCount(2000)
        mono = QFont("monospace")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self.output.setFont(mono)
        layout.addLayout(head)
        layout.addWidget(self.output)
        self.addTab(console, "Console")

        self.events = QListWidget()
        self.events.currentRowChanged.connect(lambda row: row >= 0 and self.event_selected.emit(row))
        self.addTab(self.events, "Events")

        tables, layout = self._page()
        head = QHBoxLayout()
        self.table_device = QComboBox()
        self.table_kind = QComboBox()
        self.table_kind.addItems(TABLES)
        head.addWidget(self.table_device)
        head.addWidget(self.table_kind)
        head.addStretch(1)
        self.table = QTableWidget()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addLayout(head)
        layout.addWidget(self.table)
        self.addTab(tables, "Tables")

        self.findings = QListWidget()
        self.findings.currentRowChanged.connect(
            lambda row: row >= 0 and self.finding_selected.emit(self._findings[row]))
        self.addTab(self.findings, "Findings")

        self.table_device.currentIndexChanged.connect(self.refresh_table)
        self.table_kind.currentIndexChanged.connect(self.refresh_table)
        document.changed.connect(self.refresh_devices)
        self.refresh_devices()

    def _page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(6, 6, 6, 6)
        return page, layout

    def refresh_devices(self):
        names = sorted((d.name, d.id) for d in self.document.topology.devices.values())
        if names == self._names:
            return
        self._names = names
        for combo in (self.device, self.table_device):
            chosen = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            for name, key in names:
                combo.addItem(name, key)
            combo.setCurrentIndex(max(0, combo.findData(chosen)))
            combo.blockSignals(False)
        self.refresh_table()

    def _submit(self):
        line = self.input.text().strip()
        if line and self.device.currentData():
            self.output.appendPlainText(f"{self.device.currentText()}> {line}")
            self.input.clear()
            self.command.emit(self.device.currentData(), line)

    def show_result(self, result):
        self._events = result.events if result else []
        self.events.blockSignals(True)
        self.events.clear()
        for number, event in enumerate(self._events, 1):
            name = self.document.topology.devices[event.device].name
            item = QListWidgetItem(f"{number:>4}  {name}: {event.title}  {event.text}")
            if event.kind == "drop":
                item.setForeground(QColor(theme.DANGER))
            self.events.addItem(item)
        self.events.blockSignals(False)

    def show_step(self, result, index: int):
        if result and index >= 0:
            self.events.blockSignals(True)
            self.events.setCurrentRow(index)
            self.events.blockSignals(False)
            self.tables = tables_at(result, index)
        elif result:
            self.tables = result.tables
        self.refresh_table()

    def refresh_table(self, *_):
        key = self.table_device.currentData()
        kind = self.table_kind.currentText()
        columns, rows = {"Routing": ["Source", "Network", "Next hop", "Interface"],
                         "ARP": ["Address", "MAC", "Interface"], "MAC address": ["VLAN", "MAC", "Port"],
                         "NAT": ["Protocol", "Inside", "Public"],
                         "DHCP leases": ["Address", "Client MAC", "Host"]}[kind], []
        if key in self.document.topology.devices:
            data = lambda name: self.tables.get((key, name), {}).items()
            if kind == "Routing":
                rows = [(e.source, e.network, e.via or "directly", e.iface)
                        for e in Sim(self.document.topology, self.tables).routes(key)]
            elif kind == "ARP":
                rows = [(ip, mac, iface) for ip, (mac, iface) in data("arp")]
            elif kind == "MAC address":
                rows = [(vlan, mac, port) for (vlan, mac), port in data("mac")]
            elif kind == "NAT":
                rows = [(p, f"{v[0]}:{v[1]}", f"{v[2]}:{port}") for (p, port), v in data("nat")]
            else:
                rows = [(ip, mac, host) for ip, (mac, host) in data("dhcp")]
        self.table.setColumnCount(len(columns))
        self.table.setHorizontalHeaderLabels(columns)
        self.table.setRowCount(len(rows))
        for r, values in enumerate(rows):
            for c, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(r, c, item)

    def show_findings(self, findings: list):
        self._findings = findings
        self.findings.blockSignals(True)
        self.findings.clear()
        for finding in findings:
            item = QListWidgetItem(f"[{finding.severity.upper()}]  {finding.title}")
            item.setForeground(QColor(SEVERITY_COLOR[finding.severity]))
            self.findings.addItem(item)
        self.findings.blockSignals(False)
