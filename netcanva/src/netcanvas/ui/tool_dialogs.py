"""Calculators, glossary and shortcut sheet."""
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QComboBox, QLineEdit, QPlainTextEdit

from ..core import tools
from ..core.analysis import path_between
from .dialogs import Dialog
from .inspector import label


def _output(height=240) -> QPlainTextEdit:
    box = QPlainTextEdit()
    box.setReadOnly(True)
    box.setMinimumHeight(height)
    font = QFont("monospace")
    font.setStyleHint(QFont.StyleHint.Monospace)
    box.setFont(font)
    return box


def _tool(parent, title, inputs, compute) -> Dialog:
    """A dialog that recalculates whenever an input changes."""
    dialog = Dialog(parent, title, width=640)
    out = _output()

    def refresh(*_):
        try:
            out.setPlainText(compute())
        except ValueError as error:
            out.setPlainText(str(error))

    for caption, widget in inputs:
        dialog.add_content(label(caption, "tertiary"))
        dialog.add_content(widget)
        if isinstance(widget, QComboBox):
            widget.currentIndexChanged.connect(refresh)
        else:
            widget.textChanged.connect(refresh)
    dialog.add_content(out)
    dialog.add_button("Close", on_click=dialog.accept)
    dialog.output, dialog.refresh = out, refresh
    refresh()
    return dialog


def subnet_dialog(parent) -> Dialog:
    address = QLineEdit("192.168.1.10/26")
    return _tool(parent, "Subnet calculator", [("Address / prefix", address)],
                 lambda: "\n".join(f"{k:<18} {v}" for k, v in tools.subnet_info(address.text())))


def vlsm_dialog(parent) -> Dialog:
    base = QLineEdit("192.168.1.0/24")
    needs = QPlainTextEdit("sales 60\nstaff 28\nlinks 2")

    def compute():
        plan = tools.vlsm(base.text(), tools.parse_needs(needs.toPlainText()))
        return "\n".join(f"{n:<10} {h:>5} hosts  {s:<19} {a} - {b}  broadcast {c}" for n, h, s, a, b, c in plan)

    return _tool(parent, "VLSM planner", [("Base network", base), ("Subnets (name hosts)", needs)], compute)


def convert_dialog(parent) -> Dialog:
    base = QComboBox()
    base.addItems(["Decimal", "Binary", "Hexadecimal"])
    value = QLineEdit("192.168.1.10")
    return _tool(parent, "Number converter", [("Input base", base), ("Value", value)],
                 lambda: "\n".join(f"{k:<12} {v}" for k, v in tools.convert(value.text(), base.currentText())))


def path_dialog(parent, topology) -> Dialog:
    boxes = [QComboBox(), QComboBox()]
    for index, box in enumerate(boxes):
        for device in sorted(topology.devices.values(), key=lambda d: d.name):
            box.addItem(device.name, device.id)
        box.setCurrentIndex(min(index, box.count() - 1))

    def compute():
        a, b = (box.currentData() for box in boxes)
        if not a or a == b:
            return "Choose two different devices."
        return "\n\n".join(path_between(topology, a, b))

    return _tool(parent, "Path analysis", [("From", boxes[0]), ("To", boxes[1])], compute)


def list_dialog(parent, title: str, entries: dict) -> Dialog:
    """Searchable two-column list, used for shortcuts and the glossary."""
    search = QLineEdit()
    search.setPlaceholderText("Search")

    def compute():
        needle = search.text().lower()
        return "\n".join(f"{k:<18} {v}" for k, v in entries.items()
                         if needle in f"{k} {v}".lower()) or "No match."

    return _tool(parent, title, [("Filter", search)], compute)
