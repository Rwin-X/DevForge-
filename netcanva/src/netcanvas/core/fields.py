"""Every editable setting: how it is shown, parsed and explained. Used by the UI, loader and builder."""
import re
from dataclasses import dataclass
from typing import Callable

from . import net
from .catalog import DEVICE_TYPES
from .models import Config, Pool, Route, Rule

SWITCHES = {"l2switch", "l3switch"}
ROUTERS = {"router", "firewall", "cloud"}
ROUTING = ROUTERS | {"l3switch"}
HOSTS = {"pc", "laptop", "phone", "server", "printer"}


@dataclass(frozen=True)
class Field:
    attr: str
    label: str
    kind: str  # line, check, choice, block
    parse: Callable
    format: Callable = str
    choices: tuple = ()
    hint: str = ""
    warn: Callable = lambda value: ""


def _text(value: str) -> str:
    return value.strip()


def _optional(parse):
    return lambda s: str(parse(s)) if s.strip() else ""


def _address(version=None):
    def parse(s):
        ip = net.parse_ip(s)
        if version and ip.version != version:
            raise ValueError(f"This field takes an IPv{version} address.")
        return ip
    return _optional(parse)


def _interface(version):
    return _optional(lambda s: net.parse_interface(s, version).with_prefixlen)


def _bool(s) -> bool:
    return s if isinstance(s, bool) else str(s).strip().lower() in ("1", "true", "yes", "on")


def _choice(values):
    def parse(s):
        if s not in values:
            raise ValueError(f"Choose one of: {', '.join(v or 'none' for v in values)}.")
        return s
    return parse


def _priority(s) -> int:
    try:
        value = int(s)
    except ValueError:
        value = -1
    if not 0 <= value <= 61440 or value % 4096:
        raise ValueError("STP priority is a multiple of 4096 from 0 to 61440.")
    return value


def _lines(text: str, parse_line):
    """Parse one item per line and name the failing line."""
    for number, line in enumerate(text.splitlines(), 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            yield parse_line(words)
        except ValueError as error:
            raise ValueError(f"Line {number}: {error}") from None


def _route(words):
    if len(words) != 3 or words[1] != "via":
        raise ValueError("Write a route as: 10.0.2.0/24 via 10.0.0.2")
    network, via = net.parse_network(words[0]), net.parse_ip(words[2])
    if words[0] == "default" and via.version == 6:
        network = net.parse_network("::/0")
    if network.version != via.version:
        raise ValueError("Network and next hop must use the same IP version.")
    return Route(str(network), str(via))


def _pool(words):
    if not 4 <= len(words) <= 6:
        raise ValueError("Write a pool as: name network first last [gateway] [dns]")
    network = net.parse_network(words[1])
    addresses = [net.parse_ip(w) for w in words[2:]]
    if any(a.version != 4 for a in addresses) or network.version != 4:
        raise ValueError("DHCP pools are IPv4 only in this simulator.")
    if addresses[0] not in network or addresses[1] not in network or addresses[1] < addresses[0]:
        raise ValueError("The first and last address must be inside the network and in order.")
    return Pool(words[0], str(network), *(str(a) for a in addresses))


def _pair(usage, first, second):
    def parse(words):
        if len(words) != 2:
            raise ValueError(usage)
        return first(words[0]), second(words[1])
    return parse


def parse_acls(text: str) -> dict:
    acls: dict[str, list[Rule]] = {}
    current = None
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        heading = re.fullmatch(r"\[([\w-]+)\]", line)
        if heading:
            current = acls.setdefault(heading[1], [])
            continue
        try:
            if current is None:
                raise ValueError("Start with a list name in brackets, for example [OUTSIDE_IN].")
            current.append(_rule(line.split()))
        except ValueError as error:
            raise ValueError(f"Line {number}: {error}") from None
    return acls


def _rule(words):
    usage = "Write a rule as: permit|deny ip|icmp|tcp|udp source destination [eq port]"
    if len(words) < 4 or words[0] not in ("permit", "deny") or words[1] not in ("ip", "icmp", "tcp", "udp"):
        raise ValueError(usage)
    action, proto, rest = words[0], words[1], words[2:]

    def target():
        if not rest:
            raise ValueError(usage)
        word = rest.pop(0)
        if word == "any":
            return "any"
        if word == "host":
            if not rest:
                raise ValueError(usage)
            ip = net.parse_ip(rest.pop(0))
            return f"{ip}/{ip.max_prefixlen}"
        return str(net.parse_network(word))

    src, dst, port = target(), target(), "any"
    if rest:
        if len(rest) != 2 or rest[0] != "eq" or proto not in ("tcp", "udp"):
            raise ValueError("Only tcp and udp rules can end with: eq PORT")
        if not rest[1].isdecimal() or not 1 <= int(rest[1]) <= 65535:
            raise ValueError("A port is a number from 1 to 65535.")
        port = rest[1]
    return Rule(action, proto, src, dst, port)


def rule_text(r: Rule) -> str:
    return f"{r.action} {r.proto} {r.src} {r.dst}" + (f" eq {r.port}" if r.port != "any" else "")


def _warn_host(value):
    return net.host_warning(net.parse_interface(value, 4)) if value else ""


IFACE_FIELDS = {f.attr: f for f in (
    Field("enabled", "Interface enabled", "check", _bool),
    Field("ip", "IPv4 address / prefix", "line", _interface(4), hint="192.168.1.10/24", warn=_warn_host),
    Field("dhcp", "Get address by DHCP", "check", _bool),
    Field("ip6", "IPv6 address / prefix", "line", _interface(6), hint="2001:db8:1::10/64"),
    Field("mac", "MAC address (empty = automatic)", "line", _optional(net.parse_mac)),
    Field("mode", "Port mode", "choice", _choice(("access", "trunk", "routed")),
          choices=("access", "trunk", "routed")),
    Field("vlan", "Access VLAN", "line", net.vlan_id),
    Field("native", "Trunk native VLAN", "line", net.vlan_id),
    Field("allowed", "Trunk allowed VLANs", "line", lambda s: (net.vlan_set(s), s.strip())[1]),
    Field("nat", "NAT role", "choice", _choice(("", "inside", "outside")), choices=("", "inside", "outside")),
    Field("acl_in", "Inbound ACL name", "line", _text),
    Field("acl_out", "Outbound ACL name", "line", _text),
    Field("helper", "DHCP relay (helper) address", "line", _address(4)),
)}

DEVICE_FIELDS = {f.attr: f for f in (
    Field("gateway", "Default gateway", "line", _address(4), hint="192.168.1.1"),
    Field("gateway6", "IPv6 gateway", "line", _address(6)),
    Field("dns", "DNS server", "line", _address()),
    Field("stp", "Spanning tree enabled", "check", _bool),
    Field("priority", "STP bridge priority", "line", _priority),
    Field("routes", "Static routes", "block", lambda s: list(_lines(s, _route)),
          lambda v: "\n".join(f"{r.network} via {r.via}" for r in v), hint="default via 10.0.0.1"),
    Field("ospf", "Run OSPF (simplified, single area)", "check", _bool),
    Field("static_nat", "Static NAT (inside public)", "block",
          lambda s: dict(_lines(s, _pair("Write: inside-address public-address",
                                         lambda a: str(net.parse_ip(a)), lambda a: str(net.parse_ip(a))))),
          lambda v: "\n".join(f"{a} {b}" for a, b in v.items())),
    Field("acls", "Access lists (first match wins, implicit deny)", "block", parse_acls,
          lambda v: "\n".join(line for n, rules in v.items() for line in [f"[{n}]", *map(rule_text, rules)]),
          hint="[FILTER]\ndeny tcp any host 10.0.0.5 eq 80\npermit ip any any"),
    Field("pools", "DHCP pools", "block", lambda s: list(_lines(s, _pool)),
          lambda v: "\n".join(" ".join(x for x in (p.name, p.network, p.start, p.end, p.gateway, p.dns) if x)
                              for p in v), hint="lan 192.168.1.0/24 192.168.1.100 192.168.1.200 192.168.1.1"),
    Field("records", "DNS records (name address)", "block",
          lambda s: dict(_lines(s, _pair("Write: name address", str.lower, lambda a: str(net.parse_ip(a))))),
          lambda v: "\n".join(f"{a} {b}" for a, b in v.items()), hint="web.lab 192.168.1.5"),
    Field("http", "Run HTTP server", "check", _bool),
)}


def device_fields(kind: str) -> list[Field]:
    names: list[str] = []
    if kind in HOSTS:
        names = ["gateway", "gateway6", "dns"]
    if kind in SWITCHES:
        names = ["stp", "priority", "gateway"]
    if kind in ROUTING:
        names += ["routes", "ospf", "acls", "pools", "dns"]
    if kind in ROUTERS:
        names += ["static_nat"]
    if kind in ("server", "cloud"):
        names += ["http", "records"]
    if kind == "server":
        names += ["pools"]
    return [DEVICE_FIELDS[n] for n in dict.fromkeys(names)]


def interface_names(kind: str, config: Config) -> list[str]:
    ports = [p.name for p in DEVICE_TYPES[kind].ports]
    return ports + sorted(n for n in config.interfaces if n not in ports)


def check_interface_name(kind: str, name: str) -> None:
    ports = {p.name for p in DEVICE_TYPES[kind].ports}
    if name in ports:
        return
    parent, dot, number = name.partition(".")
    if kind in ROUTERS and dot and parent in ports:
        net.vlan_id(number)
    elif kind in SWITCHES and name.startswith("Vlan"):
        net.vlan_id(name[4:])
    else:
        raise ValueError(f"'{name}' is not an interface of a {DEVICE_TYPES[kind].label}. Routers take "
                         "subinterfaces like Gi0/0.10, switches take VLAN interfaces like Vlan10.")


def iface_fields(kind: str, name: str) -> list[Field]:
    virtual = "." in name or name.startswith("Vlan")
    addressed = ["ip", "ip6", "mac"]
    if kind in HOSTS:
        names = ["enabled", "ip", "dhcp", "ip6", "mac"]
    elif kind in SWITCHES:
        names = (["enabled", *addressed, "acl_in", "acl_out", "helper"] if virtual else
                 ["enabled", "mode", "vlan", "native", "allowed"])
        if kind == "l3switch" and not virtual:
            names += addressed + ["acl_in", "acl_out"]
    elif kind in ROUTERS:
        names = ["enabled", *addressed, "nat", "acl_in", "acl_out", "helper", "dhcp"]
    else:
        names = ["enabled"]
    return [IFACE_FIELDS[n] for n in names]


def check_config(kind: str, config: Config) -> None:
    """Reject values that could not have been typed into the inspector."""
    for field_ in DEVICE_FIELDS.values():
        field_.parse(field_.format(getattr(config, field_.attr)))
    for name, iface in config.interfaces.items():
        check_interface_name(kind, name)
        for field_ in IFACE_FIELDS.values():
            field_.parse(field_.format(getattr(iface, field_.attr)))
