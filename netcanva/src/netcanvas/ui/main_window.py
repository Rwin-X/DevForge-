"""Assembles the panels and connects them to the document and the core."""
from copy import deepcopy
from pathlib import Path

from PyQt6.QtCore import QSize, QStandardPaths, Qt, QTimer
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QMenu, QScrollArea,
                             QSplitter, QStackedWidget, QVBoxLayout, QWidget)

from ..core import arrange, console, lessons, project, report
from ..core.analysis import analyze
from ..core.builder import build
from ..core.catalog import DEVICE_TYPES, LINK_TYPES
from ..core.engine import Sim
from ..core.recovery import Recovery
from ..core.topology import Topology, new_id
from . import dialogs, export, theme, tool_dialogs
from .bottom import BottomPanel
from .canvas import CanvasView, DeviceItem, ShapeItem
from .device_art import device_icon
from .document import Document
from .frameless import FramelessWindow
from .inspector import Inspector
from .panels import AnalyzePanel, LearnPanel, SimulatePanel, button
from .widgets import Toast
from .workers import run_task

FILTER = "NetCanvas project (*.netcanvas.json)"
MODES = ("Design", "Simulate", "Analyze", "Learn")
SIMPLIFICATIONS = {
    "Cabling": "No auto-MDIX: like devices need crossover, unlike devices straight-through.",
    "Spanning tree": "One instance for all VLANs; it converges instantly.",
    "Timers": "ARP, MAC, NAT, session and DHCP entries never expire.",
    "Tables": "Learned tables are cleared whenever the network configuration changes.",
    "OSPF": "Single area, computed instantly; no hello or LSA packets are shown.",
    "TCP": "Handshake, request and response only: no sequence numbers, windows or teardown.",
    "Firewall": "Stateful for permitted flows; an interface without an access list permits traffic.",
    "Wireless": "An access point has 8 client slots; no SSID, security or radio effects.",
    "Modem, cloud": "The modem is a transparent bridge; the cloud behaves as a provider router.",
    "Speed": "Bandwidth and delay are used for path cost and analysis, not for timing packets.",
    "Scope": "No real packets are sent and no real network is scanned."}
TOOLS = (("select", "Select", "V"), ("pan", "Pan", "H"), ("cable", "Cable", "C"), ("eraser", "Eraser", "X"),
         ("pen", "Pen", "P"), ("line", "Line", "L"), ("arrow", "Arrow", "A"), ("rect", "Rectangle", "R"),
         ("ellipse", "Ellipse", "E"), ("text", "Text", "T"), ("note", "Note", "N"), ("zone", "Zone", "Z"))
HINTS = {"select": "Drag to move or box-select. Del deletes. Middle drag pans, the wheel zooms.",
         "pan": "Drag to pan.", "cable": "Click one device, pick a port, then click the other.",
         "stamp": "Click the canvas to place the device. Esc returns to Select.",
         "eraser": "Drag over drawings to erase them. Devices and cables are not affected.",
         "text": "Click to place text.", "note": "Click to place a sticky note."}


class MainWindow(FramelessWindow):
    def __init__(self, data_dir: str | Path | None = None):
        super().__init__("NetCanvas")
        self.resize(1400, 860)
        folder = Path(data_dir or QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation))
        self.recovery = Recovery(folder)
        self.progress = lessons.Progress(folder / "progress.json")
        self.path: Path | None = None
        self.sim_tables: dict = {}
        self.clipboard: dict | None = None
        self.last_kind = "pc"
        self.report = None
        self._paste_count = 0
        self._busy = False
        self._generation = 0
        self._signature: tuple = ({}, {})
        self._autosaved = None
        self._analysis = None
        self.document = Document(self)
        self.view = CanvasView(self.document)
        self.buttons: dict = {}
        glossary = lessons.load_glossary()
        self.glossary = glossary
        self.templates = lessons.load_templates()

        self.inspector = Inspector(self.document, self.view, glossary)
        self.simulate = SimulatePanel(self.document, self.view, glossary)
        self.analyze_panel = AnalyzePanel(self.run_analysis, {
            "Subnet calculator": lambda: tool_dialogs.subnet_dialog(self).exec(),
            "VLSM planner": lambda: tool_dialogs.vlsm_dialog(self).exec(),
            "Number converter": lambda: tool_dialogs.convert_dialog(self).exec(),
            "Path analysis": lambda: tool_dialogs.path_dialog(self, deepcopy(self.document.topology)).exec()})
        self.learn = LearnPanel(lessons.load_lessons(), self.progress, self._check_lesson, self.show_glossary)
        self.bottom = BottomPanel(self.document)
        self.stack = QStackedWidget()
        for panel in (self.inspector, self.simulate, self.analyze_panel, self.learn):
            if panel is self.learn:
                scroll = QScrollArea()
                scroll.setWidget(panel)
                scroll.setWidgetResizable(True)
                scroll.setFrameShape(QScrollArea.Shape.NoFrame)
                panel = scroll
            self.stack.addWidget(panel)
        self.stack.setFixedWidth(310)

        root = QWidget()
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addLayout(self._build_top())
        middle = QHBoxLayout()
        middle.setSpacing(0)
        middle.addWidget(self._build_left())
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.view)
        splitter.addWidget(self.bottom)
        splitter.setStretchFactor(0, 1)
        splitter.setSizes([560, 210])
        middle.addWidget(splitter, 1)
        middle.addWidget(self.stack)
        outer.addLayout(middle, 1)
        self.hint = QLabel()
        self.hint.setObjectName("tertiary")
        self.hint.setContentsMargins(12, 4, 12, 6)
        outer.addWidget(self.hint)
        self.body_layout.addWidget(root)

        self._build_shortcuts()
        self.view.message.connect(self.show_error)
        self.view.tool_changed.connect(self._tool_changed)
        self.simulate.run_requested.connect(self.run_action)
        self.simulate.step_changed.connect(self._step_changed)
        self.bottom.event_selected.connect(self.simulate.show_step)
        self.bottom.command.connect(self.run_command)
        self.bottom.finding_selected.connect(self._show_finding)
        self.learn.load_requested.connect(self.load_lesson)
        self.analyze_panel.lesson_button.clicked.connect(self._open_finding_lesson)
        self.document.changed.connect(self._document_changed)
        self.document.stack.cleanChanged.connect(self._update_title)
        self.autosave_timer = QTimer(self)
        self.autosave_timer.timeout.connect(self.autosave)
        self.autosave_timer.start(30_000)
        self.set_mode(0)
        self.view.set_tool("select")
        self._update_title()

    # ---- construction
    def _menu_button(self, text, entries):
        widget = button(text, lambda: None)
        menu = QMenu(widget)
        self._fill_menu(menu, entries)
        widget.setMenu(menu)
        return widget

    def _fill_menu(self, menu, entries):
        for entry in entries:
            if entry is None:
                menu.addSeparator()
            elif isinstance(entry[1], list):
                self._fill_menu(menu.addMenu(entry[0]), entry[1])
            else:
                menu.addAction(entry[0]).triggered.connect(lambda _=False, f=entry[1]: f())

    def _build_top(self):
        bar = QHBoxLayout()
        bar.setContentsMargins(8, 8, 8, 8)
        stack = self.document.stack
        templates = [(name, lambda n=name: self.load_template(n)) for name in self.templates]
        bar.addWidget(self._menu_button("File", [
            ("New", self.new_project), ("Open...", self.open_project), ("Save", self.save_project),
            ("Save as...", self.save_as), None, ("New from template", templates),
            ("Export", [("PNG image", lambda: self.export("png")), ("SVG drawing", lambda: self.export("svg")),
                        ("PDF document", lambda: self.export("pdf")), None,
                        ("HTML analysis report", lambda: self.export("html")),
                        ("CSV addressing table", lambda: self.export("csv"))])]))
        arrange_menu = [(f"Align {m}", lambda m=m: self.align(m))
                        for m in ("left", "center", "right", "top", "middle", "bottom")]
        bar.addWidget(self._menu_button("Edit", [
            ("Undo", stack.undo), ("Redo", stack.redo), None, ("Copy", self.copy), ("Paste", self.paste),
            ("Duplicate", self.duplicate), ("Delete", self.delete_selection), ("Select all", self.select_all), None,
            ("Group", self.group), ("Ungroup", self.ungroup), ("Lock", lambda: self.set_locked(True)),
            ("Unlock all", self.unlock_all), ("Bring to front", lambda: self.restack(True)),
            ("Send to back", lambda: self.restack(False)), None, ("Arrange", arrange_menu + [
                ("Distribute horizontally", lambda: self.distribute("x")),
                ("Distribute vertically", lambda: self.distribute("y"))])]))
        bar.addWidget(self._menu_button("View", [
            ("Grid", lambda: self.toggle_view("show_grid")), ("Snap to grid", lambda: self.toggle_view("snap")),
            ("Rulers", lambda: self.toggle_view("show_rulers")), ("Minimap", self.toggle_minimap),
            ("Bottom panel", self.toggle_bottom), None, ("Fit", self.view.fit),
            ("Zoom in", lambda: self.view.zoom(1.25)), ("Zoom out", lambda: self.view.zoom(0.8))]))
        bar.addWidget(self._menu_button("Help", [("Keyboard shortcuts", self.show_shortcuts),
                                                 ("Simulation simplifications", self.show_simplifications),
                                                 ("Glossary", self.show_glossary)]))
        bar.addSpacing(16)
        for index, name in enumerate(MODES):
            tab = button(name, lambda i=index: self.set_mode(i), f"Ctrl+{index + 1}")
            tab.setCheckable(True)
            self.buttons[name] = tab
            bar.addWidget(tab)
        bar.addStretch(1)
        for name, slot, signal in (("Undo", stack.undo, stack.canUndoChanged),
                                   ("Redo", stack.redo, stack.canRedoChanged)):
            widget = button(name, slot)
            widget.setEnabled(False)
            signal.connect(widget.setEnabled)
            self.buttons[name] = widget
            bar.addWidget(widget)
        return bar

    def _build_left(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(8, 0, 8, 8)
        layout.setSpacing(3)
        grid = QGridLayout()
        grid.setSpacing(3)
        for i, (tool, text, key) in enumerate(TOOLS):
            widget = button(text, lambda t=tool: self.use_tool(t), f"{text} ({key})")
            widget.setCheckable(True)
            widget.setStyleSheet("padding: 4px 2px; min-width: 0;")
            self.buttons[tool] = widget
            grid.addWidget(widget, i // 2, i % 2)
        layout.addLayout(grid)

        def combo(title, pairs, apply):
            box = QComboBox()
            box.setToolTip(title)
            for text, value in pairs:
                box.addItem(f"{title}: {text}", value)
            box.activated.connect(lambda _: apply(box.currentData()))
            layout.addWidget(box)
            return box

        self.cable_box = combo("Cable", [("auto", None)] + [(t.label.replace("Copper ", ""), k)
                                                            for k, t in LINK_TYPES.items()],
                               lambda _: self.use_tool("cable"))
        colors = [(c, c) for c in theme.DRAW_COLORS]
        combo("Stroke", colors, lambda v: setattr(self.view, "style_color", v))
        combo("Fill", [("none", "")] + colors, lambda v: setattr(self.view, "style_fill", v))
        combo("Width", [(str(w), float(w)) for w in (2, 1, 4, 8, 12)],
              lambda v: setattr(self.view, "style_width", v))
        combo("Zone", [(z, z) for z in theme.ZONE_COLORS], lambda v: setattr(self.view, "style_zone", v))
        heading = QLabel("DEVICES")
        heading.setObjectName("tertiary")
        layout.addWidget(heading)
        for key, kind in DEVICE_TYPES.items():
            widget = button(kind.label, lambda k=key: self.use_stamp(k))
            widget.setIcon(device_icon(key))
            widget.setIconSize(QSize(20, 20))
            widget.setCheckable(True)
            widget.setStyleSheet("text-align: left; padding: 3px 10px;")
            self.buttons[f"stamp:{key}"] = widget
            layout.addWidget(widget)
        layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidget(panel)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFixedWidth(224)
        return scroll

    def shortcut_table(self) -> list:
        stack = self.document.stack
        table = [(key, text, lambda t=tool: self.use_tool(t)) for tool, text, key in TOOLS]
        table += [("Esc", "Back to Select", lambda: self.use_tool("select")),
                  ("D", "Place the last device type", lambda: self.use_stamp(self.last_kind)),
                  ("U", "Bring selected cables up or down", self.toggle_selected_links),
                  ("Del", "Delete", self.delete_selection), ("Backspace", "Delete", self.delete_selection),
                  ("Ctrl+N", "New", self.new_project), ("Ctrl+O", "Open", self.open_project),
                  ("Ctrl+S", "Save", self.save_project), ("Ctrl+Shift+S", "Save as", self.save_as),
                  ("Ctrl+Z", "Undo", stack.undo), ("Ctrl+Shift+Z", "Redo", stack.redo), ("Ctrl+Y", "Redo", stack.redo),
                  ("Ctrl+C", "Copy", self.copy), ("Ctrl+V", "Paste", self.paste),
                  ("Ctrl+D", "Duplicate", self.duplicate), ("Ctrl+A", "Select all", self.select_all),
                  ("Ctrl+G", "Group", self.group), ("Ctrl+Shift+G", "Ungroup", self.ungroup),
                  ("Ctrl+L", "Lock", lambda: self.set_locked(True)), ("Ctrl+Shift+L", "Unlock all", self.unlock_all),
                  ("Ctrl+]", "Bring to front", lambda: self.restack(True)),
                  ("Ctrl+[", "Send to back", lambda: self.restack(False)),
                  ("F", "Fit to view", self.view.fit), ("Ctrl+=", "Zoom in", lambda: self.view.zoom(1.25)),
                  ("Ctrl+-", "Zoom out", lambda: self.view.zoom(0.8)), ("F1", "Shortcut sheet", self.show_shortcuts)]
        table += [(f"Ctrl+{i + 1}", f"{name} view", lambda i=i: self.set_mode(i)) for i, name in enumerate(MODES)]
        table += [(f"Alt+{arrow}", f"Nudge {arrow.lower()}", lambda d=d: self.nudge(*d)) for arrow, d in
                  (("Left", (-1, 0)), ("Right", (1, 0)), ("Up", (0, -1)), ("Down", (0, 1)))]
        return table

    def _build_shortcuts(self):
        for key, _, slot in self.shortcut_table():
            QShortcut(QKeySequence(key), self).activated.connect(slot)

    # ---- tools and modes
    def use_tool(self, tool: str):
        self.view.set_tool(tool, self.cable_box.currentData() if tool == "cable" else None)

    def use_stamp(self, kind: str):
        self.last_kind = kind
        self.view.set_tool("stamp", kind)

    def _tool_changed(self, key: str):
        tool = key.split(":")[0]
        active = key if tool == "stamp" else tool
        for name, widget in self.buttons.items():
            if widget.isCheckable() and name not in MODES:
                widget.setChecked(name == active)
        self.hint.setText(HINTS.get(tool, "Drag to draw. Esc returns to Select."))

    def set_mode(self, index: int):
        self.stack.setCurrentIndex(index)
        for i, name in enumerate(MODES):
            self.buttons[name].setChecked(i == index)
        tab = {1: 1, 2: 3}.get(index)
        if tab is not None:
            self.bottom.setCurrentIndex(tab)

    def toggle_view(self, attribute: str):
        setattr(self.view, attribute, not getattr(self.view, attribute))
        self.view.viewport().update()

    def toggle_minimap(self):
        self.view.minimap.setVisible(self.view.minimap.isHidden())

    def toggle_bottom(self):
        self.bottom.setVisible(self.bottom.isHidden())

    # ---- editing
    def _selected(self):
        scene = self.view.canvas
        return scene.selected("devices"), scene.selected("links"), scene.selected("shapes")

    def delete_selection(self):
        self.document.remove(*self._selected())

    def toggle_selected_links(self):
        for key in self.view.canvas.selected("links"):
            self.document.update("links", key, "up", not self.document.topology.links[key].up)

    def copy(self):
        devices, _, shapes = self._selected()
        if devices or shapes:
            self.clipboard = arrange.copy_objects(self.document.topology, devices, shapes)
            self._paste_count = 0

    def paste(self):
        if self.clipboard:
            self._paste_count += 1
            self.view.canvas.select(self.document.paste(self.clipboard, 48 * self._paste_count))

    def duplicate(self):
        self.copy()
        self.paste()

    def select_all(self):
        self.view.canvas.select(list(self.view.canvas.items_by_id))

    def _set_on_selection(self, text, attribute, value_for):
        changes = []
        devices, _, shapes = self._selected()
        for collection, keys in (("devices", devices), ("shapes", shapes)):
            for key in keys:
                obj = deepcopy(getattr(self.document.topology, collection)[key])
                setattr(obj, attribute, value_for(obj))
                changes.append((collection, key, obj))
        self.document.commit(text, changes)
        self.view.canvas.select([key for _, key, _ in changes])

    def group(self):
        group = new_id()
        self._set_on_selection("Group", "group", lambda _: group)

    def ungroup(self):
        self._set_on_selection("Ungroup", "group", lambda _: "")

    def set_locked(self, value: bool):
        self._set_on_selection("Lock" if value else "Unlock", "locked", lambda _: value)

    def unlock_all(self):
        changes = []
        for collection in ("devices", "shapes"):
            for key, obj in getattr(self.document.topology, collection).items():
                if obj.locked:
                    copy = deepcopy(obj)
                    copy.locked = False
                    changes.append((collection, key, copy))
        self.document.commit("Unlock all", changes)

    def restack(self, front: bool):
        t = self.document.topology
        values = [o.z for o in (*t.devices.values(), *t.shapes.values())] or [0]
        z = max(values) + 1 if front else min(values) - 1
        self._set_on_selection("Change order", "z", lambda _: z)

    def _boxes(self) -> dict:
        boxes = {}
        for item in self.view.canvas.selectedItems():
            if isinstance(item, DeviceItem):
                boxes[("devices", item.model.id)] = (item.model.x - 28, item.model.y - 28, 56, 56)
            elif isinstance(item, ShapeItem):
                r = item.rect()
                boxes[("shapes", item.model.id)] = (r.x(), r.y(), r.width(), r.height())
        return boxes

    def align(self, mode: str):
        self.document.move(arrange.align(self._boxes(), mode), "Align")

    def distribute(self, axis: str):
        self.document.move(arrange.distribute(self._boxes(), axis), "Distribute")

    def nudge(self, dx: int, dy: int):
        self.document.move({key: (dx * 24, dy * 24) for key in self._boxes()}, "Nudge")

    # ---- simulation and analysis
    def _network_signature(self) -> tuple:
        """Everything that can change a simulation result; positions and drawings are left out."""
        t = self.document.topology
        return ({d.id: (d.kind, d.name, d.config) for d in t.devices.values()}, dict(t.links))

    def _document_changed(self):
        signature = self._network_signature()
        if signature != self._signature:
            self._signature = signature
            self._generation += 1
            self.sim_tables = {}
            if self.simulate.result is not None:
                self.simulate.load(None)
            self.bottom.tables = {}
            self.bottom.show_result(None)
            self.bottom.refresh_table()

    def _simulate(self, work, deliver):
        """Run work(sim) on a snapshot in a worker; drop the answer if the network changed meanwhile."""
        snapshot, tables, generation = deepcopy(self.document.topology), self.sim_tables, self._generation

        def job(ctx):
            sim = Sim(snapshot, tables)
            return generation, work(sim), sim.tables

        def done(value):
            made_for, answer, new_tables = value
            if made_for == self._generation:
                self.sim_tables = new_tables
                deliver(answer)

        return run_task(job, on_result=done, on_error=self.show_error, owner=self)

    def _show_result(self, result):
        if result is None:
            return
        self.bottom.tables = result.tables
        self.bottom.show_result(result)
        self.simulate.load(result)

    def run_action(self, action: str, device_id: str, target: str):
        self._simulate(lambda sim: sim.run(action, device_id, target), self._show_result)

    def run_command(self, device_id: str, line: str):
        def deliver(answer):
            text, result = answer
            self.bottom.output.appendPlainText(text)
            self.bottom.tables = self.sim_tables
            self.bottom.refresh_table()
            self._show_result(result)

        if device_id in self.document.topology.devices:
            self._simulate(lambda sim: console.execute(sim, device_id, line), deliver)

    def _step_changed(self, index: int):
        self.bottom.show_step(self.simulate.result, index)

    def run_analysis(self):
        if self._analysis is not None:
            self._analysis.cancel()
        snapshot = deepcopy(self.document.topology)

        def job(ctx):
            def progress(fraction):
                ctx.check()
                ctx.progress(fraction)
            return analyze(snapshot, progress=progress)

        self.analyze_panel.progress.setText("Analyzing...")
        self.report = None
        self._analysis = run_task(job, on_result=self._analysis_done, on_error=self.show_error, owner=self,
                                  on_progress=lambda f, _: self.analyze_panel.progress.setText(
                                      f"Testing reachability: {f:.0%}"))

    def _analysis_done(self, result):
        self.report = result
        self.analyze_panel.show_report(result)
        self.bottom.show_findings(result.findings)
        self.bottom.setCurrentIndex(3)
        self.bottom.setVisible(True)

    def _show_finding(self, finding):
        self._finding = finding
        self.set_mode(2)
        self.view.highlight([o for o in finding.objects])
        title = next((l["title"] for l in self.learn.lessons if l["id"] == finding.lesson), "")
        self.analyze_panel.detail.setText(f"{finding.title}\n\nWhy it matters: {finding.why}\n\n"
                                          f"How to fix: {finding.fix}\n\nRelated lesson: {title}")
        self.analyze_panel.lesson_button.setVisible(bool(title))

    def _open_finding_lesson(self):
        self.learn.select(self._finding.lesson)
        self.set_mode(3)

    # ---- learning
    def _check_lesson(self, lesson):
        return lessons.check(lesson, deepcopy(self.document.topology))

    def _replace_document(self, topology: Topology) -> None:
        self.path = None
        self.document.reset(topology)
        self.recovery.clear()
        self._update_title()
        self.view.fit()

    def load_lesson(self, lesson: dict):
        if self._may_discard():
            self._replace_document(lessons.start(lesson))

    def load_template(self, name: str):
        if not self._busy and self._may_discard():
            self._replace_document(build(self.templates[name]))

    def show_shortcuts(self):
        entries = {key: text for key, text, _ in self.shortcut_table()}
        tool_dialogs.list_dialog(self, "Keyboard shortcuts", entries).exec()

    def show_simplifications(self):
        tool_dialogs.list_dialog(self, "Simulation simplifications", SIMPLIFICATIONS).exec()

    def show_glossary(self):
        entries = {k.split(":")[-1]: v for k, v in self.glossary.items()}
        tool_dialogs.list_dialog(self, "Glossary", entries).exec()

    def show_error(self, text: str):
        Toast.show_message(self, str(text), kind="error", ms=4500)

    # ---- files
    def _update_title(self, *_):
        name = self.path.name if self.path else "Untitled"
        mark = "" if self.document.stack.isClean() else " *"
        self.setWindowTitle(f"NetCanvas - {name}{mark}")

    def _may_discard(self) -> bool:
        return self.document.stack.isClean() or dialogs.confirm(
            self, "Unsaved changes", "Discard the changes to this project?", ok="Discard", danger=True)

    def new_project(self):
        if not self._busy and self._may_discard():
            self._replace_document(Topology())

    def open_project(self):
        if self._busy or not self._may_discard():
            return
        name, _ = QFileDialog.getOpenFileName(self, "Open project", "", FILTER)
        if name:
            self.load_path(Path(name))

    def load_path(self, path: Path):
        self._set_busy(True)
        run_task(lambda ctx: (path, project.load(path)), on_result=self._loaded,
                 on_error=self._io_failed, owner=self)

    def _loaded(self, result):
        path, topology = result
        self._set_busy(False)
        self._replace_document(topology)
        self.path = path
        self._update_title()

    def _ask_path(self, suggestion: str, filters: str) -> Path | None:
        name, _ = QFileDialog.getSaveFileName(self, "Save", suggestion, filters)
        return Path(name) if name else None

    def save_as(self):
        if not self._busy and (path := self._ask_path("network.netcanvas.json", FILTER)):
            self.save_to(path)

    def save_project(self):
        if self.path is None:
            self.save_as()
        elif not self._busy:
            self.save_to(self.path)

    def save_to(self, path: Path):
        data = project.to_dict(self.document.topology)  # snapshot on the UI thread
        self._set_busy(True)
        self.document.stack.setClean()  # the clean mark belongs to this snapshot, not to later edits
        run_task(lambda ctx: (project.write(data, path), path)[1], on_result=self._saved,
                 on_error=self._save_failed, owner=self)

    def _saved(self, path: Path):
        self.path = path
        self._set_busy(False)
        self.recovery.clear()
        self._update_title()
        Toast.show_message(self, "Project saved")

    def _save_failed(self, error):
        self.document.stack.resetClean()
        self._io_failed(error)

    def _io_failed(self, error):
        self._set_busy(False)
        self.show_error(error)

    def _set_busy(self, busy: bool):
        self._busy = busy
        self.centralWidget().setEnabled(not busy)

    def export(self, kind: str, path: Path | None = None):
        labels = {"png": "PNG (*.png)", "svg": "SVG (*.svg)", "pdf": "PDF (*.pdf)",
                  "html": "HTML (*.html)", "csv": "CSV (*.csv)"}
        path = path or self._ask_path(f"network.{kind}", labels[kind])
        if not path:
            return
        snapshot = deepcopy(self.document.topology)
        if kind in ("html", "csv"):
            def job(ctx):
                text = (report.html_report(analyze(snapshot, progress=lambda _: ctx.check())) if kind == "html"
                        else report.addressing_csv(snapshot))
                project.write_text(text, path)

            run_task(job, on_result=lambda _: Toast.show_message(self, "Exported"),
                     on_error=self.show_error, owner=self)
            return
        chosen = [i.model.id for i in self.view.canvas.selectedItems()]
        try:
            export.render(self.view.canvas, str(path), kind)
            Toast.show_message(self, "Exported")
        except ValueError as error:
            self.show_error(str(error))
        self.view.canvas.select(chosen)

    # ---- autosave
    def autosave(self):
        stack = self.document.stack
        state = (self._generation, stack.index())
        if stack.isClean() or state == self._autosaved:
            return
        self._autosaved = state
        data = project.to_dict(self.document.topology)
        run_task(lambda ctx: self.recovery.save(data), on_error=self.show_error, owner=self)

    def offer_recovery(self):
        topology = self.recovery.pending()
        if topology is None:
            return
        if dialogs.confirm(self, "Recover work", "NetCanvas did not close normally. Restore the autosaved network?",
                           ok="Restore"):
            self.document.reset(topology)
            self.document.stack.resetClean()
            self._update_title()
            self.view.fit()
        else:
            self.recovery.clear()

    def closeEvent(self, event):
        if not self._busy and self._may_discard():
            if self._analysis is not None:
                self._analysis.cancel()
            self.simulate.stop()
            self.autosave_timer.stop()
            self.recovery.clear()
            event.accept()
        else:
            event.ignore()
