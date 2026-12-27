"""Simulate, Analyze and Learn side panels."""
from PyQt6.QtCore import QPointF, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (QComboBox, QHBoxLayout, QListWidget, QListWidgetItem, QPushButton, QSlider,
                             QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ..core.engine import Result
from . import theme
from .inspector import label

ACTIONS = (("Ping", "ping"), ("Traceroute", "traceroute"), ("DNS lookup", "dns"),
           ("HTTP request", "http"), ("DHCP lease", "dhcp"))
LAYER_MAP = {"Ethernet": "OSI 2 / Link", "ARP": "OSI 2-3 / Link", "IPv4": "OSI 3 / Internet",
             "IPv6": "OSI 3 / Internet", "NDP": "OSI 3 / Internet", "ICMP": "OSI 3 / Internet",
             "TCP": "OSI 4 / Transport", "UDP": "OSI 4 / Transport", "DNS": "OSI 7 / Application",
             "DHCP": "OSI 7 / Application", "HTTP": "OSI 7 / Application"}


def button(text, slot, tip="", role=""):
    widget = QPushButton(text)
    widget.setToolTip(tip)
    widget.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    if role:
        widget.setObjectName(role)
    widget.clicked.connect(lambda _=False: slot())
    return widget


def column(widget: QWidget) -> QVBoxLayout:
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(12, 10, 12, 12)
    layout.setSpacing(6)
    return layout


def row(*widgets) -> QHBoxLayout:
    layout = QHBoxLayout()
    for widget in widgets:
        layout.addWidget(widget)
    return layout


class SimulatePanel(QWidget):
    run_requested = pyqtSignal(str, str, str)
    step_changed = pyqtSignal(int)

    def __init__(self, document, view, glossary):
        super().__init__()
        self.document, self.view, self.glossary = document, view, glossary
        self.result: Result | None = None
        self._names: list = []
        self.index = -1
        self.playing = False
        self._fraction = 0.0
        self.timer = QTimer(self)
        self.timer.setInterval(30)
        self.timer.timeout.connect(self._tick)
        layout = column(self)
        self.action = QComboBox()
        for text, key in ACTIONS:
            self.action.addItem(text, key)
        self.source = QComboBox()
        self.target = QComboBox()
        self.target.setEditable(True)
        for title, widget in (("Action", self.action), ("From", self.source),
                              ("Target (device, address or name)", self.target)):
            layout.addWidget(label(title, "tertiary"))
            layout.addWidget(widget)
        layout.addWidget(button("Run", self.request, role="primary"))
        self.play_button = button("Play", self.toggle_play)
        layout.addLayout(row(button("Back", lambda: self.step(-1)), self.play_button,
                             button("Next", lambda: self.step(1))))
        self.speed = QSlider(Qt.Orientation.Horizontal)
        self.speed.setRange(1, 10)
        self.speed.setValue(4)
        layout.addWidget(label("Speed", "tertiary"))
        layout.addWidget(self.speed)
        self.status = label("Run an action to see every step. Protocols are simplified; see Help.")
        layout.addWidget(self.status)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(2)
        self.tree.setHeaderLabels(["Packet field", "Value"])
        self.tree.setColumnWidth(0, 130)
        self.tree.currentItemChanged.connect(self._explain)
        layout.addWidget(self.tree, 1)
        self.help = label("Select a field to see what it means. Changed fields are highlighted.", "tertiary")
        layout.addWidget(self.help)
        document.changed.connect(self.refresh_devices)
        self.refresh_devices()

    def refresh_devices(self):
        names = sorted((d.name, d.id) for d in self.document.topology.devices.values())
        if names == self._names:
            return
        self._names = names
        chosen, typed = self.source.currentData(), self.target.currentText()
        self.source.clear()
        for name, key in names:
            self.source.addItem(name, key)
        self.source.setCurrentIndex(max(0, self.source.findData(chosen)))
        self.target.clear()
        self.target.addItems([n for n, _ in names])
        self.target.setCurrentText(typed)

    def request(self):
        if self.source.currentData():
            self.run_requested.emit(self.action.currentData(), self.source.currentData(),
                                    self.target.currentText())

    def load(self, result):
        self.stop()
        self.result, self.index = result, -1
        self.tree.clear()
        if result is None:
            self.status.setText("The network changed. Run the action again.")
        else:
            summary = "\n".join(result.lines) or ("Success" if result.ok else "Failed")
            self.status.setText(f"{summary}\n{len(result.events)} steps. Press Play or Next.")
        self.step_changed.emit(-1)

    def toggle_play(self):
        if self.playing:
            self.stop()
        elif self.result and self.result.events:
            if self.index >= len(self.result.events) - 1:
                self.index = -1
            self.playing = True
            self.play_button.setText("Pause")
            self.step(1)

    def stop(self):
        self.playing = False
        self.play_button.setText("Play")
        self.timer.stop()
        self.view.packet = None
        self.view.viewport().update()

    def step(self, delta: int):
        if not self.result or not self.result.events:
            return
        self.index = max(0, min(len(self.result.events) - 1, self.index + delta))
        self.show_step(self.index)

    def show_step(self, index: int):
        self.index = index
        event = self.result.events[index]
        items = self.view.canvas.items_by_id
        self.status.setText(f"Step {index + 1} of {len(self.result.events)}: {event.title}\n{event.text}")
        self.tree.clear()
        for layer, values in event.layers.items():
            top = QTreeWidgetItem([layer, LAYER_MAP.get(layer, "")])
            self.tree.addTopLevelItem(top)
            for name, value in values.items():
                child = QTreeWidgetItem([name, str(value)])
                if f"{layer}.{name}" in event.changed:
                    for c in (0, 1):
                        child.setForeground(c, QColor(theme.ACCENT))
                top.addChild(child)
            top.setExpanded(True)
        self._fraction = 0.0
        animate = event.kind == "tx" and event.device in items and event.peer in items
        self.view.packet = QPointF(items[event.device].pos()) if animate else None
        if animate or self.playing:
            self.timer.start()
        else:
            self.timer.stop()
        self.view.viewport().update()
        self.step_changed.emit(index)

    def _tick(self):
        event = self.result.events[self.index]
        items = self.view.canvas.items_by_id
        self._fraction += 0.012 * self.speed.value()
        fraction = min(1.0, self._fraction)
        if self.view.packet is not None:
            a, b = items[event.device].pos(), items[event.peer].pos()
            self.view.packet = a + (b - a) * fraction
            self.view.viewport().update()
        if fraction < 1.0:
            return
        if self.playing and self.index < len(self.result.events) - 1:
            self.step(1)
        elif self.playing:
            self.stop()
        else:
            self.timer.stop()

    def _explain(self, item, _previous):
        if item:
            text = self.glossary.get(item.text(0))
            self.help.setText(f"{item.text(0)}: {text}" if text else "")


class AnalyzePanel(QWidget):
    def __init__(self, run, tools: dict):
        super().__init__()
        layout = column(self)
        layout.addWidget(button("Run analysis", run, role="primary"))
        self.progress = label("", "tertiary")
        layout.addWidget(self.progress)
        self.detail = label("Run the analysis, then select a finding below to highlight it.")
        layout.addWidget(self.detail)
        self.lesson_button = button("Open related lesson", lambda: None)
        self.lesson_button.hide()
        layout.addWidget(self.lesson_button)
        self.stats = QTreeWidget()
        self.stats.setHeaderLabels(["Statistic", "Value"])
        self.stats.setColumnWidth(0, 170)
        layout.addWidget(self.stats, 1)
        layout.addWidget(label("TOOLS", "tertiary"))
        for text, slot in tools.items():
            layout.addWidget(button(text, slot))

    def show_report(self, report):
        self.progress.setText(f"{len(report.findings)} findings")
        self.stats.clear()
        for name, value in report.stats:
            self.stats.addTopLevelItem(QTreeWidgetItem([str(name), str(value)]))
        subnets = QTreeWidgetItem(["Subnets", str(len(report.subnets))])
        for net, used, free in report.subnets:
            subnets.addChild(QTreeWidgetItem([net, f"{used} used, {free} free"]))
        matrix = QTreeWidgetItem(["Reachability", f"{sum(report.matrix.values())} of {len(report.matrix)}"])
        for (a, b), ok in report.matrix.items():
            matrix.addChild(QTreeWidgetItem([f"{a} to {b}", "yes" if ok else "no"]))
        self.stats.addTopLevelItems([subnets, matrix])
        subnets.setExpanded(True)


class LearnPanel(QWidget):
    load_requested = pyqtSignal(dict)

    def __init__(self, lessons: list, progress, check, open_glossary):
        super().__init__()
        self.lessons, self.progress, self._check = lessons, progress, check
        self.hint_index = 0
        layout = column(self)
        self.list = QListWidget()
        self.list.setMaximumHeight(210)
        for lesson in lessons:
            self.list.addItem(QListWidgetItem())
        layout.addWidget(self.list)
        self.text = label("")
        self.task = label("", "secondary")
        layout.addWidget(self.text)
        layout.addWidget(self.task)
        layout.addWidget(button("Load topology", self.load, role="primary"))
        layout.addLayout(row(button("Check", self.check), button("Hint", self.hint)))
        self.feedback = label("")
        layout.addWidget(self.feedback)
        layout.addStretch(1)
        layout.addWidget(button("Glossary", open_glossary))
        self.list.currentRowChanged.connect(self.show_lesson)
        self.refresh_titles()
        self.list.setCurrentRow(0)

    @property
    def current(self) -> dict:
        return self.lessons[max(0, self.list.currentRow())]

    def refresh_titles(self):
        for i, lesson in enumerate(self.lessons):
            prefix = "" if lesson.get("kind") == "challenge" else f"Level {lesson['level']}: "
            done = "  [done]" if lesson["id"] in self.progress.done else ""
            self.list.item(i).setText(prefix + lesson["title"] + done)

    def select(self, lesson_id: str):
        for i, lesson in enumerate(self.lessons):
            if lesson["id"] == lesson_id:
                self.list.setCurrentRow(i)

    def show_lesson(self, _row):
        self.hint_index = 0
        self.text.setText(self.current["text"])
        self.task.setText("Task: " + self.current["task"])
        self.feedback.setText("")

    def load(self):
        self.load_requested.emit(self.current)

    def check(self):
        results = self._check(self.current)
        lines = [f"{'PASS' if ok else 'FAIL'}  {text}" + (f"\n      {detail}" if detail and not ok else "")
                 for text, ok, detail in results]
        if all(ok for _, ok, _ in results):
            self.progress.complete(self.current["id"])
            self.refresh_titles()
            lines.append("Task complete.")
        self.feedback.setText("\n".join(lines))

    def hint(self):
        hints = self.current.get("hints", [])
        if hints:
            self.hint_index = min(self.hint_index + 1, len(hints))
            self.feedback.setText("\n".join(f"Hint {i + 1}: {h}" for i, h in enumerate(hints[: self.hint_index])))
