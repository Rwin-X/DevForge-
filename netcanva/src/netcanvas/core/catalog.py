"""Static description of device and link types."""
from dataclasses import dataclass

ETHERNET, FIBER, SERIAL, WIRELESS = "ethernet", "fiber", "serial", "wireless"


@dataclass(frozen=True)
class Port:
    name: str
    media: str


@dataclass(frozen=True)
class DeviceType:
    key: str
    label: str
    prefix: str
    ports: tuple[Port, ...]
    mdi: str  # copper pinout class: "host" or "switch"

    def port(self, name: str) -> Port | None:
        return next((p for p in self.ports if p.name == name), None)


@dataclass(frozen=True)
class LinkType:
    key: str
    label: str
    media: str
    bandwidth_mbps: float
    delay_ms: float
    length_m: float
    max_length_m: float | None


def _ports(pattern: str, numbers, media: str = ETHERNET) -> tuple[Port, ...]:
    return tuple(Port(pattern.format(n), media) for n in numbers)


def _device(key, label, prefix, mdi, *groups) -> DeviceType:
    return DeviceType(key, label, prefix, tuple(p for g in groups for p in g), mdi)


DEVICE_TYPES: dict[str, DeviceType] = {d.key: d for d in (
    _device("pc", "PC", "PC", "host", _ports("Eth{}", [0])),
    _device("laptop", "Laptop", "Laptop", "host", _ports("Eth{}", [0]), _ports("Wlan{}", [0], WIRELESS)),
    _device("phone", "Phone", "Phone", "host", _ports("Wlan{}", [0], WIRELESS)),
    _device("server", "Server", "Server", "host", _ports("Eth{}", [0, 1])),
    _device("printer", "Printer", "Printer", "host", _ports("Eth{}", [0]), _ports("Wlan{}", [0], WIRELESS)),
    _device("hub", "Hub", "Hub", "switch", _ports("Port{}", range(1, 9))),
    _device("l2switch", "L2 Switch", "SW", "switch",
            _ports("Fa0/{}", range(1, 25)), _ports("Gi0/{}", [1, 2]), _ports("SFP0/{}", [1, 2], FIBER)),
    _device("l3switch", "L3 Switch", "MLS", "switch",
            _ports("Gi0/{}", range(1, 25)), _ports("SFP0/{}", range(1, 5), FIBER)),
    _device("router", "Router", "R", "host",
            _ports("Gi0/{}", range(3)), _ports("Se0/0/{}", [0, 1], SERIAL), _ports("SFP0/{}", [0], FIBER)),
    _device("firewall", "Firewall", "FW", "host", _ports("Gi0/{}", range(4))),
    _device("ap", "Access Point", "AP", "host", _ports("Eth{}", [0]), _ports("Radio{}", range(1, 9), WIRELESS)),
    _device("modem", "Modem", "Modem", "switch", _ports("Eth{}", [0]), _ports("Se{}", [0], SERIAL)),
    _device("cloud", "Internet Cloud", "Internet", "switch",
            _ports("Eth{}", range(4)), _ports("Se{}", [0, 1], SERIAL), _ports("Fiber{}", [0, 1], FIBER)),
)}

LINK_TYPES: dict[str, LinkType] = {t.key: t for t in (
    LinkType("straight", "Copper straight-through", ETHERNET, 1000, 0.1, 3, 100),
    LinkType("crossover", "Copper crossover", ETHERNET, 1000, 0.1, 3, 100),
    LinkType("fiber", "Fiber", FIBER, 10000, 0.05, 100, None),
    LinkType("serial", "Serial", SERIAL, 2, 5, 10, None),
    LinkType("wireless", "Wireless", WIRELESS, 300, 2, 15, None),
)}


def copper_for(kind_a: str, kind_b: str) -> str:
    """Classic pinout rule (simplified: auto-MDIX is not modelled)."""
    same = DEVICE_TYPES[kind_a].mdi == DEVICE_TYPES[kind_b].mdi
    return "crossover" if same else "straight"


def link_type_for(media: str, kind_a: str, kind_b: str) -> str:
    if media == ETHERNET:
        return copper_for(kind_a, kind_b)
    return {FIBER: "fiber", SERIAL: "serial", WIRELESS: "wireless"}[media]
