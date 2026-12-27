"""Layer 2 forwarding rules and a simplified single-instance spanning tree."""
import heapq
from collections import deque

from .fields import SWITCHES
from .models import Iface
from .net import auto_mac, vlan_set
from .topology import Topology

BRIDGES = SWITCHES | {"hub", "ap", "modem"}
_DEFAULT = Iface()


def iface_of(device, name: str) -> Iface:
    return device.config.interfaces.get(name, _DEFAULT)


def mac_of(device, name: str) -> str:
    return iface_of(device, name).mac or auto_mac(device.id, name)


def stp_cost(mbps: float) -> int:
    return 2 if mbps >= 10000 else 4 if mbps >= 1000 else 19 if mbps >= 100 else 100


def switch_edges(topology: Topology) -> list:
    """Up links that join two switches."""
    d = topology.devices
    return [l for l in topology.links.values()
            if d[l.a.device_id].kind in SWITCHES and d[l.b.device_id].kind in SWITCHES
            and topology.port_up(l.a.device_id, l.a.port)]


def spanning_tree(topology: Topology) -> tuple[set, dict]:
    """Return blocked (device, port) pairs and the root bridge of every STP switch."""
    d = topology.devices
    edges = [l for l in switch_edges(topology) if d[l.a.device_id].config.stp and d[l.b.device_id].config.stp]
    adjacent: dict[str, list] = {i: [] for i, x in d.items() if x.kind in SWITCHES and x.config.stp}
    for link in edges:
        for here, there in ((link.a, link.b), (link.b, link.a)):
            adjacent[here.device_id].append((there.device_id, stp_cost(link.bandwidth_mbps), link,
                                             there.port, here.port))
    bid = {i: (d[i].config.priority, auto_mac(i, "stp")) for i in adjacent}
    roots, distance, tree = {}, {}, set()
    for root in sorted(adjacent, key=bid.get):
        if root in roots:
            continue
        distance[root], queue = 0, [(0, bid[root], root)]
        while queue:
            cost, _, node = heapq.heappop(queue)
            if node in roots:
                continue
            roots[node] = root
            for other, step, *_ in adjacent[node]:
                if cost + step < distance.get(other, float("inf")):
                    distance[other] = cost + step
                    heapq.heappush(queue, (cost + step, bid[other], other))
    for node, neighbours in adjacent.items():
        if roots[node] != node:
            best = min(neighbours, key=lambda n: (distance[n[0]] + n[1], bid[n[0]], n[3], n[4]))
            tree.add(best[2].id)
    blocked = set()
    for link in edges:
        if link.id not in tree:
            end = max((link.a, link.b), key=lambda e: (distance[e.device_id], bid[e.device_id], e.port))
            blocked.add((end.device_id, end.port))
    return blocked, roots


def send_tag(device, port: str, vlan: int):
    """Tag used when a switch sends a VLAN out of a port; False if the port does not carry it."""
    iface = iface_of(device, port)
    if iface.mode == "access":
        return None if iface.vlan == vlan else False
    if iface.mode == "trunk" and vlan in vlan_set(iface.allowed):
        return None if vlan == iface.native else vlan
    return False


def arrive(topology: Topology, device, port: str, tag):
    """What a device does with a frame: (local interface, vlan, [(out port, tag)], drop reason)."""
    def others():
        return [p for p, _ in _ports(topology, device.id) if p != port]

    if device.kind in SWITCHES:
        iface = iface_of(device, port)
        if iface.mode == "routed":
            return (port if tag is None else None), None, [], ""
        if iface.mode == "access":
            if tag not in (None, iface.vlan):
                return None, None, [], f"Frame tagged VLAN {tag} arrived on an access port of VLAN {iface.vlan}."
            vlan = iface.vlan
        else:
            vlan = iface.native if tag is None else tag
            if vlan not in vlan_set(iface.allowed):
                return None, None, [], f"VLAN {vlan} is not allowed on this trunk."
        outs = [(p, t) for p in others() if (t := send_tag(device, p, vlan)) is not False]
        svi = f"Vlan{vlan}"
        return (svi if svi in device.config.interfaces else None), vlan, outs, ""
    if device.kind in BRIDGES:
        return None, None, [(p, tag) for p in others()], ""
    name = port if tag is None else f"{port}.{tag}"
    if tag is not None and name not in device.config.interfaces:
        return None, None, [], f"Tagged VLAN {tag} frame, but there is no subinterface {name}."
    return name, None, [], ""


def _ports(topology, device_id):
    for link in topology.links_of(device_id):
        for end in (link.a, link.b):
            if end.device_id == device_id:
                yield end.port, link


def origins(topology: Topology, device, name: str) -> list:
    """Where a frame sent by an interface leaves the device: [(port, tag)]."""
    if name.startswith("Vlan") and device.kind in SWITCHES:
        vlan = int(name[4:])
        return [(p, t) for p, _ in _ports(topology, device.id) if (t := send_tag(device, p, vlan)) is not False]
    port, dot, number = name.partition(".")
    return [(port, int(number) if dot else None)]


def segment(topology: Topology, blocked: set, device_id: str, name: str) -> list[tuple[str, str]]:
    """All layer 3 interfaces that share a broadcast domain with this one."""
    start = topology.devices[device_id]
    queue = deque((device_id, p, t) for p, t in origins(topology, start, name))
    seen, found = set(), {}
    while queue:
        sender, port, tag = queue.popleft()
        if (sender, port) in blocked or not topology.port_up(sender, port):
            continue
        end = topology.peer(sender, port)
        key = (end.device_id, end.port, tag)
        if key in seen or (end.device_id, end.port) in blocked:
            continue
        seen.add(key)
        device = topology.devices[end.device_id]
        local, _, outs, _ = arrive(topology, device, end.port, tag)
        if local and local in device.config.interfaces and device.config.interfaces[local].enabled:
            if (device.id, local) != (device_id, name):
                found[(device.id, local)] = True
        queue.extend((device.id, p, t) for p, t in outs)
    return list(found)

