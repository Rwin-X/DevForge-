"""Alignment, distribution and copy/paste. Pure geometry over model objects."""
from copy import deepcopy

from .models import Endpoint
from .topology import Topology, new_id


def align(boxes: dict, mode: str) -> dict:
    """boxes: key -> (x, y, width, height). Returns key -> (dx, dy)."""
    if len(boxes) < 2:
        return {}
    left = min(b[0] for b in boxes.values())
    top = min(b[1] for b in boxes.values())
    right = max(b[0] + b[2] for b in boxes.values())
    bottom = max(b[1] + b[3] for b in boxes.values())
    rules = {"left": lambda x, y, w, h: (left - x, 0), "right": lambda x, y, w, h: (right - x - w, 0),
             "top": lambda x, y, w, h: (0, top - y), "bottom": lambda x, y, w, h: (0, bottom - y - h),
             "center": lambda x, y, w, h: ((left + right) / 2 - x - w / 2, 0),
             "middle": lambda x, y, w, h: (0, (top + bottom) / 2 - y - h / 2)}
    return {k: rules[mode](*b) for k, b in boxes.items()}


def distribute(boxes: dict, axis: str) -> dict:
    """Space box centres evenly between the two outermost ones; axis is 'x' or 'y'."""
    if len(boxes) < 3:
        return {}
    i = 0 if axis == "x" else 1
    centre = lambda k: boxes[k][i] + boxes[k][i + 2] / 2
    order = sorted(boxes, key=centre)
    step = (centre(order[-1]) - centre(order[0])) / (len(order) - 1)
    moves = {}
    for n, key in enumerate(order):
        delta = centre(order[0]) + n * step - centre(key)
        moves[key] = (delta, 0) if axis == "x" else (0, delta)
    return moves


def copy_objects(topology: Topology, device_ids, shape_ids) -> dict:
    ids = set(device_ids)
    return {"devices": [deepcopy(topology.devices[i]) for i in device_ids],
            "links": [deepcopy(l) for l in topology.links.values()
                      if l.a.device_id in ids and l.b.device_id in ids],
            "shapes": [deepcopy(topology.shapes[i]) for i in shape_ids]}


def paste_changes(topology: Topology, clip: dict, offset: float) -> list:
    """Changes that insert fresh copies: new ids, new names, automatic MAC addresses."""
    mapping, groups, taken, changes = {}, {}, [], []

    def regroup(group):
        return groups.setdefault(group, new_id()) if group else ""

    for source in clip["devices"]:
        device = deepcopy(source)
        mapping[source.id] = device.id = new_id()
        if topology.find(device.name) or device.name in taken:
            device.name = topology.next_name(device.kind, taken)
        taken.append(device.name)
        device.x, device.y, device.group = device.x + offset, device.y + offset, regroup(device.group)
        device.locked = False
        for iface in device.config.interfaces.values():
            iface.mac = ""
        changes.append(("devices", device.id, device))
    for source in clip["links"]:
        link = deepcopy(source)
        link.id = new_id()
        link.a = Endpoint(mapping[link.a.device_id], link.a.port)
        link.b = Endpoint(mapping[link.b.device_id], link.b.port)
        changes.append(("links", link.id, link))
    for source in clip["shapes"]:
        shape = deepcopy(source)
        shape.id, shape.group, shape.locked = new_id(), regroup(shape.group), False
        shape.points = [[x + offset, y + offset] for x, y in shape.points]
        changes.append(("shapes", shape.id, shape))
    return changes
