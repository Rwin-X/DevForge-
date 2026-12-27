"""Editable document. Every change is one reversible command that swaps whole objects."""
from copy import deepcopy

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtGui import QUndoCommand, QUndoStack

from ..core import arrange
from ..core.topology import Topology


class Document(QObject):
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.topology = Topology()
        self.stack = QUndoStack(self)  # no limit by default

    def reset(self, topology: Topology) -> None:
        self.topology = topology
        self.stack.clear()
        self.changed.emit()

    def commit(self, text: str, changes: list, merge: str = "") -> None:
        """changes: [(collection, key, new object or None)]."""
        full = [(c, k, getattr(self.topology, c).get(k), new) for c, k, new in changes]
        if full:
            self.stack.push(Change(self, text, full, merge))

    def update(self, collection: str, key: str, attr: str, value, merge: str = "") -> None:
        obj = deepcopy(getattr(self.topology, collection)[key])
        if getattr(obj, attr) != value:
            setattr(obj, attr, value)
            self.commit(f"Edit {attr}", [(collection, key, obj)], merge)

    def add_device(self, kind: str, x: float, y: float) -> str:
        device = self.topology.create_device(kind, x, y)
        self.commit(f"Add {device.name}", [("devices", device.id, device)])
        return device.id

    def add_link(self, a, b, kind=None) -> None:
        link = self.topology.create_link(a, b, kind)
        self.commit("Connect cable", [("links", link.id, link)])

    def add_shape(self, shape) -> None:
        self.commit(f"Draw {shape.kind}", [("shapes", shape.id, shape)])

    def remove(self, device_ids=(), link_ids=(), shape_ids=()) -> None:
        t = self.topology
        devices = [i for i in device_ids if not t.devices[i].locked]
        links = set(link_ids) | {l.id for i in devices for l in t.links_of(i)}
        shapes = [i for i in shape_ids if not t.shapes[i].locked]
        self.commit("Delete", [("devices", i, None) for i in devices] + [("links", i, None) for i in links]
                    + [("shapes", i, None) for i in shapes])

    def move(self, moves: dict, text: str = "Move") -> None:
        """moves: {(collection, id): (dx, dy)}. Locked objects stay."""
        changes = []
        for (collection, key), (dx, dy) in moves.items():
            obj = deepcopy(getattr(self.topology, collection)[key])
            if obj.locked or (abs(dx) < 1e-6 and abs(dy) < 1e-6):
                continue
            if collection == "devices":
                obj.x, obj.y = obj.x + dx, obj.y + dy
            else:
                obj.points = [[x + dx, y + dy] for x, y in obj.points]
            changes.append((collection, key, obj))
        self.commit(text, changes)

    def paste(self, clip: dict, offset: float) -> list:
        changes = arrange.paste_changes(self.topology, clip, offset)
        self.commit("Paste", changes)
        return [key for _, key, _ in changes]

    def rename(self, device_id: str, name: str, merge: str = "") -> None:
        self.topology.check_name(name, device_id)
        self.update("devices", device_id, "name", name, merge)


class Change(QUndoCommand):
    def __init__(self, document, text, changes, merge):
        super().__init__(text)
        self.document, self.changes, self.merge = document, changes, merge

    def _apply(self, new: bool):
        for collection, key, before, after in self.changes:
            self.document.topology.put(collection, key, after if new else before)
        self.document.changed.emit()

    def redo(self):
        self._apply(True)

    def undo(self):
        self._apply(False)

    def id(self):
        return 1 if self.merge else -1

    def mergeWith(self, other):
        if other.merge != self.merge:
            return False
        c, k, before, _ = self.changes[0]
        self.changes = [(c, k, before, other.changes[0][3])]
        return True
