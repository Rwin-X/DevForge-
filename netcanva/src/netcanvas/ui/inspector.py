"""Right-hand editor for the selection. Values apply as you type, once they are valid."""
from copy import deepcopy

from PyQt6 import sip
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QLabel, QLineEdit, QPlainTextEdit, QScrollArea,
                             QVBoxLayout, QWidget)

from ..core import fields, l2
from ..core.catalog import DEVICE_TYPES, LINK_TYPES
from ..core.models import Iface
from . import theme

SHAPE_KINDS = ("rect", "ellipse")


def label(text: str, name: str = "secondary") -> QLabel:
    widget = QLabel(text)
    widget.setObjectName(name)
    widget.setWordWrap(True)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    return widget


class Inspector(QScrollArea):
    def __init__(self, document, view, glossary: dict):
        super().__init__()
        self.document, self.view, self.glossary = document, view, glossary
        self._busy = False
        self._iface: dict[str, str] = {}
        self.editors: dict[str, QWidget] = {}
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        view.canvas.selectionChanged.connect(self.rebuild)
        document.changed.connect(self._external_change)
        self.rebuild()

    def _external_change(self):
        if not self._busy:
            self.rebuild()

    # widgets
    def _add(self, widget):
        self.form.addWidget(widget)
        return widget

    def _field(self, key, title, kind, value, apply, choices=(), hint=""):
        """apply(value) stores it and returns a warning; ValueError explains a wrong value."""
        error = label("", "tertiary")
        error.hide()

        def commit(new):
            try:
                self._busy = True
                warning = apply(new) or ""
                color = theme.WARNING
            except ValueError as problem:
                warning, color = str(problem), theme.DANGER
            finally:
                self._busy = False
            error.setText(warning)
            error.setStyleSheet(f"color: {color};")
            error.setVisible(bool(warning))

        if kind == "check":
            editor = QCheckBox(title)
            editor.setChecked(bool(value))
            editor.toggled.connect(commit)
        else:
            self._add(label(title, "tertiary"))
            if kind == "choice":
                editor = QComboBox()
                for choice in choices:
                    editor.addItem(str(choice) or "none", choice)
                editor.setCurrentIndex(max(0, editor.findData(value)))
                editor.currentIndexChanged.connect(lambda _: commit(editor.currentData()))
            elif kind == "block":
                editor = QPlainTextEdit(value)
                editor.setPlaceholderText(hint)
                editor.setMinimumHeight(88)
                editor.textChanged.connect(lambda: commit(editor.toPlainText()))
            else:
                editor = QLineEdit(value)
                editor.setPlaceholderText(hint)
                editor.textEdited.connect(commit)
        self.editors[key] = editor
        self._add(editor)
        self._add(error)
        return editor

    def rebuild(self):
        if sip.isdeleted(self.view.canvas):  # selection signals can fire during shutdown
            return
        self.editors = {}
        old = self.takeWidget()
        if old is not None:  # may be the sender of the current signal, so delete it later
            old.hide()
            old.setParent(self)
            old.deleteLater()
        body = QWidget()
        self.form = QVBoxLayout(body)
        self.form.setContentsMargins(12, 10, 12, 12)
        self.form.setSpacing(5)
        self.form.setAlignment(Qt.AlignmentFlag.AlignTop)
        chosen = self.view.canvas.selectedItems()
        t = self.document.topology
        items = [(i.collection, i.model.id) for i in chosen if i.model.id in getattr(t, i.collection)]
        if len(items) == 1:
            collection, key = items[0]
            getattr(self, f"_show_{collection}")(key)
        else:
            self._show_summary(len(items))
        self.setWidget(body)

    def _show_summary(self, count):
        t = self.document.topology
        self._add(label(f"{count} objects selected" if count else "Project", "title"))
        self._add(label(f"Devices: {len(t.devices)}\nLinks: {len(t.links)}\nDrawings: {len(t.shapes)}"))
        self._add(label("LAYERS", "tertiary"))
        for name, layer in t.layers.items():
            for attr in ("visible", "locked"):
                def apply(value, name=name, attr=attr):
                    self.document.update("layers", name, attr, value)
                self._field(f"layer.{name}.{attr}", f"{name.title()}: {attr}", "check",
                            getattr(layer, attr), apply)

    def _show_devices(self, key):
        device = self.document.topology.devices[key]
        kind = device.kind
        self._add(label(DEVICE_TYPES[kind].label, "title"))
        self._add(label("What is this? " + self.glossary.get(f"device:{kind}", "")))

        def rename(value):
            self.document.rename(key, value.strip(), f"{key}:name")

        self._field("name", "Hostname", "line", device.name, rename)
        self._field("locked", "Locked in place", "check", device.locked,
                    lambda v: self.document.update("devices", key, "locked", v))
        self._interface_section(key, device)
        for spec in fields.device_fields(kind):
            self._config_field(key, spec, None)
        peers = []
        for link in self.document.topology.links_of(key):
            mine, other = (link.a, link.b) if link.a.device_id == key else (link.b, link.a)
            peers.append(f"{mine.port}  to  {self.document.topology.devices[other.device_id].name} {other.port}")
        self._add(label("CONNECTIONS\n" + ("\n".join(sorted(peers)) or "none"), "tertiary"))

    def _interface_section(self, key, device):
        names = fields.interface_names(device.kind, device.config)
        current = self._iface.get(key)
        if current not in names:
            connected = [n for n in names if self.document.topology.link_at(key, n)]
            current = (list(device.config.interfaces) or connected or names)[0]
        self._add(label("INTERFACE", "tertiary"))
        selector = self._add(QComboBox())
        selector.addItems(names)
        selector.setCurrentText(current)

        def choose(name):
            self._iface[key] = name
            self.rebuild()

        selector.textActivated.connect(choose)
        self.editors["interface"] = selector
        if device.kind in fields.ROUTERS | fields.SWITCHES:
            new = self._add(QLineEdit())
            new.setPlaceholderText("New interface: Gi0/0.10 or Vlan10, then Enter")

            def create():
                name = new.text().strip()
                try:
                    fields.check_interface_name(device.kind, name)
                except ValueError as problem:
                    self.view.message.emit(str(problem))
                    return
                config = deepcopy(self.document.topology.devices[key].config)
                config.interfaces.setdefault(name, Iface())
                self._iface[key] = name
                self.document.update("devices", key, "config", config)
                self.rebuild()

            new.returnPressed.connect(create)
            self.editors["new_interface"] = new
        self._add(label(f"Automatic MAC: {l2.mac_of(device, current)}", "tertiary"))
        for spec in fields.iface_fields(device.kind, current):
            self._config_field(key, spec, current)

    def _config_field(self, key, spec, iface):
        config = self.document.topology.devices[key].config
        owner = config.interfaces.get(iface, Iface()) if iface else config
        value = getattr(owner, spec.attr)
        shown = value if spec.kind in ("check", "choice") else spec.format(value)

        def apply(raw):
            parsed = spec.parse(raw)
            updated = deepcopy(self.document.topology.devices[key].config)
            target = updated.interfaces.setdefault(iface, Iface()) if iface else updated
            setattr(target, spec.attr, parsed)
            self.document.update("devices", key, "config", updated, f"{key}:{iface}:{spec.attr}")
            return spec.warn(parsed)

        self._field(spec.attr, spec.label, spec.kind, shown, apply, spec.choices, spec.hint)

    def _show_links(self, key):
        t = self.document.topology
        link = t.links[key]
        a, b = t.devices[link.a.device_id], t.devices[link.b.device_id]
        self._add(label(LINK_TYPES[link.kind].label, "title"))
        self._add(label("What is this? " + self.glossary.get(f"link:{link.kind}", "")))
        self._add(label(f"{a.name} {link.a.port}  to  {b.name} {link.b.port}\n"
                        f"Status: {t.link_status(key).replace('_', ' ')}"))

        def change(attr, convert):
            def apply(value):
                updated = deepcopy(self.document.topology.links[key])
                setattr(updated, attr, convert(value))
                self.document.topology.validate_link(updated)
                self.document.update("links", key, attr, convert(value), f"{key}:{attr}")
            return apply

        def number(text):
            try:
                return float(text)
            except ValueError:
                raise ValueError("Enter a number.") from None

        same = [k for k, v in LINK_TYPES.items() if v.media == LINK_TYPES[link.kind].media]
        self._field("kind", "Cable type", "choice", link.kind, change("kind", str), same)
        self._field("up", "Link is up", "check", link.up, change("up", bool))
        for attr, title in (("bandwidth_mbps", "Bandwidth (Mbps)"), ("delay_ms", "Delay (ms)"),
                            ("length_m", "Length (m)")):
            self._field(attr, title, "line", f"{getattr(link, attr):g}", change(attr, number))

    def _show_shapes(self, key):
        shape = self.document.topology.shapes[key]
        self._add(label(f"Drawing: {shape.kind}", "title"))
        self._add(label("Drawings never affect the simulation."))

        def change(attr, convert=lambda v: v):
            return lambda v: self.document.update("shapes", key, attr, convert(v), f"{key}:{attr}")

        def width(text):
            try:
                value = float(text)
            except ValueError:
                value = 0
            if not 0.5 <= value <= 30:
                raise ValueError("The line width is between 0.5 and 30.")
            return value

        if shape.kind == "zone":
            self._field("zone", "Zone type", "choice", shape.zone, change("zone"), tuple(theme.ZONE_COLORS))
        else:
            self._field("color", "Stroke color", "choice", shape.color, change("color"), tuple(theme.DRAW_COLORS))
            self._field("width", "Line width", "line", f"{shape.width:g}", change("width", width))
        if shape.kind in SHAPE_KINDS:
            self._field("fill", "Fill color", "choice", shape.fill, change("fill"), ("", *theme.DRAW_COLORS))
        if shape.kind in ("text", "note", "zone"):
            self._field("text", "Text", "block", shape.text, change("text", lambda v: v[:500]))
        self._field("locked", "Locked in place", "check", shape.locked, change("locked"))
