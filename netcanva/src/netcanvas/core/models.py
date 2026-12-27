"""Plain data classes. Objects in a Topology are replaced, never mutated, by the editor."""
from dataclasses import dataclass, field


@dataclass
class Iface:
    ip: str = ""
    ip6: str = ""
    mac: str = ""
    dhcp: bool = False
    enabled: bool = True
    mode: str = "access"  # access, trunk, routed (switches only)
    vlan: int = 1
    native: int = 1
    allowed: str = "1-4094"
    nat: str = ""  # "", inside, outside
    acl_in: str = ""
    acl_out: str = ""
    helper: str = ""


@dataclass
class Rule:
    action: str
    proto: str
    src: str
    dst: str
    port: str = "any"


@dataclass
class Route:
    network: str
    via: str


@dataclass
class Pool:
    name: str
    network: str
    start: str
    end: str
    gateway: str = ""
    dns: str = ""


@dataclass
class Config:
    interfaces: dict[str, Iface] = field(default_factory=dict)
    gateway: str = ""
    gateway6: str = ""
    dns: str = ""
    stp: bool = True
    priority: int = 32768
    routes: list[Route] = field(default_factory=list)
    ospf: bool = False
    static_nat: dict[str, str] = field(default_factory=dict)  # inside address -> public address
    acls: dict[str, list[Rule]] = field(default_factory=dict)
    pools: list[Pool] = field(default_factory=list)
    records: dict[str, str] = field(default_factory=dict)
    http: bool = False


@dataclass
class Device:
    id: str
    kind: str
    name: str
    x: float
    y: float
    z: float = 0.0
    locked: bool = False
    group: str = ""
    config: Config = field(default_factory=Config)


@dataclass(frozen=True)
class Endpoint:
    device_id: str
    port: str


@dataclass
class Link:
    id: str
    kind: str
    a: Endpoint
    b: Endpoint
    bandwidth_mbps: float
    delay_ms: float
    length_m: float
    up: bool = True


@dataclass
class Shape:
    id: str
    kind: str  # pen, line, arrow, rect, ellipse, text, note, zone
    points: list[list[float]]
    color: str = "white"
    fill: str = ""
    width: float = 2.0
    text: str = ""
    zone: str = "LAN"
    z: float = 0.0
    locked: bool = False
    group: str = ""

    @property
    def layer(self) -> str:
        return "zones" if self.kind == "zone" else "annotations"


@dataclass
class Layer:
    visible: bool = True
    locked: bool = False
