"""The network graph and the rules that keep it physically valid."""
import math
import uuid

from .catalog import DEVICE_TYPES, LINK_TYPES, WIRELESS, copper_for, link_type_for
from .models import Device, Endpoint, Layer, Link

UP, DOWN, WRONG_CABLE = "up", "down", "wrong_cable"
LAYERS = ("network", "annotations", "zones")
SHAPE_KINDS = ("pen", "line", "arrow", "rect", "ellipse", "text", "note", "zone")


class TopologyError(ValueError):
    pass


def new_id() -> str:
    return uuid.uuid4().hex[:12]


class Topology:
    def __init__(self) -> None:
        self.devices: dict[str, Device] = {}
        self.links: dict[str, Link] = {}
        self.shapes: dict = {}
        self.layers: dict[str, Layer] = {name: Layer() for name in LAYERS}
        self._index: dict | None = None

    def put(self, collection: str, key: str, value) -> None:
        """Insert, replace or (value None) delete one object."""
        target = getattr(self, collection)
        if value is None:
            target.pop(key, None)
        else:
            target[key] = value
        if collection == "links":
            self._index = None

    def next_name(self, kind: str, taken=()) -> str:
        prefix = DEVICE_TYPES[kind].prefix
        used = {d.name.casefold() for d in self.devices.values()} | {t.casefold() for t in taken}
        n = 1
        while f"{prefix}{n}".casefold() in used:
            n += 1
        return f"{prefix}{n}"

    def create_device(self, kind: str, x: float, y: float) -> Device:
        if kind not in DEVICE_TYPES:
            raise TopologyError(f"Unknown device type '{kind}'.")
        return Device(new_id(), kind, self.next_name(kind), float(x), float(y))

    def add_device(self, device: Device) -> None:
        if device.kind not in DEVICE_TYPES:
            raise TopologyError(f"Unknown device type '{device.kind}'.")
        if device.id in self.devices:
            raise TopologyError(f"Duplicate device id '{device.id}'.")
        self.check_name(device.name, device.id)
        if not (math.isfinite(device.x) and math.isfinite(device.y)):
            raise TopologyError("Device position must be a finite number.")
        self.devices[device.id] = device

    def check_name(self, name: str, device_id: str) -> None:
        if not name or len(name) > 32 or any(c.isspace() for c in name):
            raise TopologyError("A hostname needs 1-32 characters and no spaces.")
        if any(d.name.casefold() == name.casefold() and d.id != device_id for d in self.devices.values()):
            raise TopologyError(f"The hostname '{name}' is already in use.")

    def find(self, name: str) -> Device | None:
        return next((d for d in self.devices.values() if d.name.casefold() == name.casefold()), None)

    def remove_device(self, device_id: str) -> None:
        for link in self.links_of(device_id):
            self.put("links", link.id, None)
        del self.devices[device_id]

    @property
    def index(self) -> dict:
        """(device, port) -> link, and device -> links. Rebuilt only after link changes."""
        if self._index is None:
            self._index = {}
            for link in self.links.values():
                for end in (link.a, link.b):
                    self._index[(end.device_id, end.port)] = link
                    self._index.setdefault(end.device_id, []).append(link)
        return self._index

    def links_of(self, device_id: str) -> list[Link]:
        return list(self.index.get(device_id, ()))

    def link_at(self, device_id: str, port: str) -> Link | None:
        return self.index.get((device_id, port))

    def peer(self, device_id: str, port: str) -> Endpoint | None:
        link = self.link_at(device_id, port)
        if link is None:
            return None
        return link.b if link.a == Endpoint(device_id, port) else link.a

    def free_ports(self, device_id: str, media: str | None = None) -> list[str]:
        kind = DEVICE_TYPES[self.devices[device_id].kind]
        return [p.name for p in kind.ports
                if (media is None or p.media == media) and self.link_at(device_id, p.name) is None]

    def create_link(self, a: Endpoint, b: Endpoint, kind: str | None = None) -> Link:
        """Build a link; kind=None picks the correct cable for the two ports."""
        if kind is None:
            port = self._port(a)
            self._port(b)
            kind = link_type_for(port.media, self.devices[a.device_id].kind, self.devices[b.device_id].kind)
        if kind not in LINK_TYPES:
            raise TopologyError(f"Unknown link type '{kind}'.")
        t = LINK_TYPES[kind]
        link = Link(new_id(), kind, a, b, t.bandwidth_mbps, t.delay_ms, t.length_m)
        self.validate_link(link)
        return link

    def _port(self, end: Endpoint):
        device = self.devices.get(end.device_id)
        if device is None:
            raise TopologyError("The link refers to a device that does not exist.")
        port = DEVICE_TYPES[device.kind].port(end.port)
        if port is None:
            raise TopologyError(f"{device.name} has no port '{end.port}'.")
        return port

    def validate_link(self, link: Link) -> None:
        if link.kind not in LINK_TYPES:
            raise TopologyError(f"Unknown link type '{link.kind}'.")
        t = LINK_TYPES[link.kind]
        if link.a.device_id == link.b.device_id:
            raise TopologyError("A cable cannot connect a device to itself.")
        for end in (link.a, link.b):
            port = self._port(end)
            name = self.devices[end.device_id].name
            if port.media != t.media:
                raise TopologyError(f"{t.label} does not fit {name} {end.port}, which is a {port.media} port.")
            used = self.link_at(end.device_id, end.port)
            if used is not None and used.id != link.id:
                raise TopologyError(f"{name} {end.port} is already connected.")
        kinds = {self.devices[link.a.device_id].kind, self.devices[link.b.device_id].kind}
        if t.media == WIRELESS and "ap" not in kinds:
            raise TopologyError("A wireless link needs an access point at one end.")
        for label, value in (("Bandwidth", link.bandwidth_mbps), ("Delay", link.delay_ms),
                             ("Length", link.length_m)):
            if not math.isfinite(value) or value < 0 or (label == "Bandwidth" and value == 0):
                raise TopologyError(f"{label} is out of range.")
        if t.max_length_m and link.length_m > t.max_length_m:
            raise TopologyError(f"{t.label} is limited to {t.max_length_m:g} m; use fiber for longer runs.")

    def add_link(self, link: Link) -> None:
        if link.id in self.links:
            raise TopologyError(f"Duplicate link id '{link.id}'.")
        self.validate_link(link)
        self.put("links", link.id, link)

    def link_status(self, link_id: str) -> str:
        link = self.links[link_id]
        if not link.up:
            return DOWN
        if link.kind in ("straight", "crossover"):
            expected = copper_for(self.devices[link.a.device_id].kind, self.devices[link.b.device_id].kind)
            if link.kind != expected:
                return WRONG_CABLE
        return UP

    def port_up(self, device_id: str, port: str) -> bool:
        link = self.link_at(device_id, port)
        if link is None or self.link_status(link.id) != UP:
            return False
        for end in (link.a, link.b):
            iface = self.devices[end.device_id].config.interfaces.get(end.port)
            if iface is not None and not iface.enabled:
                return False
        return True
