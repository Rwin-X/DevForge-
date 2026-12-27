"""Static findings, design checks and statistics for a topology."""
import ipaddress
from collections import Counter
from dataclasses import dataclass
from itertools import combinations

from . import l2
from .engine import Sim
from .fields import HOSTS, ROUTING, SWITCHES, rule_text
from .net import host_warning
from .topology import DOWN, WRONG_CABLE, Topology

SEVERITY = ("error", "warning", "info")
MATRIX_LIMIT = 30
LARGE_DOMAIN = 50


@dataclass
class Finding:
    severity: str
    code: str
    title: str
    why: str
    fix: str
    objects: tuple = ()
    lesson: str = ""


# code: (severity, why it matters, how to fix, lesson id)
RULES = {
    "dup-ip": ("error", "Two interfaces with one address make delivery unpredictable.", "Give each interface its own address.", "l03"),
    "dup-mac": ("error", "Switches cannot tell the two interfaces apart.", "Remove the manual MAC address on one of them.", "l02"),
    "overlap": ("error", "Overlapping subnets confuse routing decisions.", "Use subnets that do not contain each other.", "l03"),
    "mask": ("error", "Hosts on one segment disagree about which addresses are local.", "Use the same prefix on the whole segment.", "l03"),
    "gw-missing": ("warning", "The host cannot leave its own subnet.", "Set the default gateway to the router address.", "l04"),
    "gw-outside": ("error", "A gateway must be reachable directly, inside the subnet.", "Use the router address of this subnet.", "l04"),
    "gw-unknown": ("error", "Nothing on the segment owns the gateway address.", "Use the address of the router interface.", "l04"),
    "reserved": ("error", "The network and broadcast addresses have special meanings.", "Choose a usable host address.", "l03"),
    "cable": ("error", "The link stays down with the wrong pinout.", "Unlike devices: straight-through. Like devices: crossover.", "l00"),
    "isolated": ("warning", "A device without a link cannot communicate.", "Connect it, or remove it.", "l00"),
    "link-down": ("warning", "Traffic cannot use this link.", "Select the link and bring it up.", "l00"),
    "vlan-mismatch": ("error", "Frames change VLAN or are dropped between the two ends.", "Use the same VLAN or trunk on both ends.", "l05"),
    "trunk-mismatch": ("error", "One end tags frames and the other does not.", "Set both ports to trunk, or both to access.", "l05"),
    "native-mismatch": ("error", "Untagged frames leak from one VLAN into another.", "Use the same native VLAN on both ends.", "l05"),
    "loop-l2": ("error", "Without spanning tree, broadcasts circle forever.", "Enable STP or remove a cable.", "l10"),
    "loop-stp": ("info", "The loop is redundancy; spanning tree keeps one path blocked.", "No action needed.", "l10"),
    "unreachable": ("error", "These hosts cannot talk to each other.", "Run a ping in Simulate to see where it stops.", "l04"),
    "filtered": ("info", "An access list blocks this traffic.", "No action if intended; otherwise change the rule.", "l09"),
    "no-return": ("error", "The request arrives but the reply has no way back.", "Add a route back to the source subnet.", "l04"),
    "loop-l3": ("error", "Packets bounce between routers until TTL expires.", "Correct the static routes.", "l04"),
    "spof-device": ("warning", "If this device fails, the network splits.", "Add a redundant path or device.", "l10"),
    "spof-link": ("info", "If this link fails, part of the network is cut off.", "Add a second path.", "l10"),
    "bottleneck": ("warning", "Much faster links feed this slow one.", "Increase its bandwidth.", "l10"),
    "big-domain": ("warning", "Every broadcast interrupts every host in the domain.", "Split it with VLANs and routing.", "l05"),
    "flat": ("warning", "One segment lets any compromised host reach everything.", "Separate user groups into VLANs.", "l05"),
    "servers": ("warning", "Servers share a segment with clients, with no filtering between them.", "Move servers to their own VLAN or a DMZ.", "l09"),
    "no-firewall": ("warning", "The Internet edge has no stateful filtering.", "Place a firewall between the cloud and the inside.", "l09"),
    "any-any": ("warning", "A permit ip any any rule filters nothing.", "Permit only what is needed.", "l09"),
    "shadowed": ("warning", "An earlier rule already matches, so this one never applies.", "Move the specific rule above the general one.", "l09"),
    "mgmt-vlan": ("info", "The default VLAN is where unused and unknown ports end up.", "Move management to a dedicated VLAN.", "l09"),
}


def make(code, title, *objects) -> Finding:
    severity, why, fix, lesson = RULES[code]
    return Finding(severity, code, title, why, fix, tuple(objects), lesson)


# ---- graph helpers
def device_graph(topology: Topology) -> dict:
    graph: dict = {i: [] for i in topology.devices}
    for link in topology.links.values():
        if topology.port_up(link.a.device_id, link.a.port):
            graph[link.a.device_id].append((link.b.device_id, link.id))
            graph[link.b.device_id].append((link.a.device_id, link.id))
    return graph


def cut_points(graph: dict) -> tuple[set, set]:
    """Articulation devices and bridge links (Tarjan, iterative)."""
    order, low, points, bridges, clock = {}, {}, set(), set(), 0
    for root in graph:
        if root in order:
            continue
        children = 0
        order[root] = low[root] = clock = clock + 1
        stack = [(root, None, iter(graph[root]))]
        while stack:
            node, via, neighbours = stack[-1]
            step = next(neighbours, None)
            if step is not None:
                other, link = step
                if link == via:
                    continue
                if other in order:
                    low[node] = min(low[node], order[other])
                else:
                    order[other] = low[other] = clock = clock + 1
                    children += node == root
                    stack.append((other, link, iter(graph[other])))
                continue
            stack.pop()
            if stack:
                parent = stack[-1][0]
                low[parent] = min(low[parent], low[node])
                if low[node] > order[parent]:
                    bridges.add(via)
                if parent != root and low[node] >= order[parent]:
                    points.add(parent)
        if children > 1:
            points.add(root)
    return points, bridges


def has_cycle(edges) -> bool:
    parent: dict = {}

    def root(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for link in edges:
        a, b = root(link.a.device_id), root(link.b.device_id)
        if a == b:
            return True
        parent[a] = b
    return False


def domains(sim: Sim) -> list[list]:
    """Groups of addressed interfaces (device, interface, ip) that share a broadcast domain."""
    topology = sim.t
    table = {(d, n): [] for d in topology.devices for n, _ in sim.addresses(d)}
    for d in topology.devices:
        for n, ip in sim.addresses(d):
            table[(d, n)].append(ip)
    seen, groups = set(), []
    for key in table:
        if key in seen:
            continue
        members = [key, *l2.segment(topology, sim.blocked, *key)]
        seen.update(members)
        groups.append([(d, n, ip) for d, n in members for ip in table.get((d, n), [])])
    return groups


def collision_domains(topology: Topology) -> int:
    """Each working link is one domain, merged wherever a hub or wireless radio shares the medium."""
    live = [l for l in topology.links.values() if topology.port_up(l.a.device_id, l.a.port)]
    group = {l.id: l.id for l in live}

    def root(x):
        while group[x] != x:
            x = group[x]
        return x

    shared: dict = {}
    for l in live:
        for end in (l.a, l.b):
            kind = topology.devices[end.device_id].kind
            if kind == "hub" or (kind == "ap" and l.kind == "wireless"):
                if end.device_id in shared:
                    group[root(l.id)] = root(shared[end.device_id])
                shared[end.device_id] = l.id
    return len({root(x) for x in group})


# ---- checks
def _addressing(t, sim, groups, add):
    owners: dict = {}
    for d in t.devices:
        for n, ip in sim.addresses(d):
            owners.setdefault(str(ip.ip), []).append(d)
            if host_warning(ip):
                add("reserved", f"{t.devices[d].name} {n} uses a reserved address ({ip.ip})", d)
    for address, ids in owners.items():
        if len(ids) > 1:
            add("dup-ip", f"Duplicate IP {address}: {', '.join(t.devices[i].name for i in ids)}", *ids)
    macs: dict = {}
    for d in t.devices.values():
        for n, iface in d.config.interfaces.items():
            if iface.mac:
                macs.setdefault(iface.mac, []).append(d.id)
    for mac, ids in macs.items():
        if len(ids) > 1:
            add("dup-mac", f"Duplicate MAC {mac}", *ids)
    nets = {ip.network for d in t.devices for _, ip in sim.addresses(d)}
    for a, b in combinations(sorted(nets, key=str), 2):
        if a.version == b.version and a.overlaps(b):
            add("overlap", f"Subnets {a} and {b} overlap")
    for group in groups:
        v4 = [(d, ip) for d, _, ip in group if ip.version == 4]
        if len({ip.network for _, ip in v4}) > 1:
            add("mask", "Different subnets or prefixes on one segment: "
                + ", ".join(sorted({str(ip.network) for _, ip in v4})), *{d for d, _ in v4})
    routers_exist = any(d.kind in ROUTING for d in t.devices.values())
    for d in t.devices.values():
        if d.kind not in HOSTS:
            continue
        for n, ip in sim.addresses(d.id):
            if ip.version != 4:
                continue
            lease = sim.tables.get((d.id, "lease"), {}).get(n)
            gateway = lease[1] if lease else d.config.gateway
            if not gateway:
                if routers_exist:
                    add("gw-missing", f"{d.name} has no default gateway", d.id)
            elif ipaddress.ip_address(gateway) not in ip.network:
                add("gw-outside", f"{d.name}: gateway {gateway} is outside {ip.network}", d.id)
            else:
                group = next(g for g in groups if (d.id, n, ip) in g)
                if not any(str(i.ip) == gateway for x, _, i in group if x != d.id):
                    add("gw-unknown", f"{d.name}: no device here owns gateway {gateway}", d.id)


def _layer2(t, sim, add):
    for d in t.devices.values():
        if not t.links_of(d.id):
            add("isolated", f"{d.name} is not connected", d.id)
    for l in t.links.values():
        a, b = t.devices[l.a.device_id], t.devices[l.b.device_id]
        label = f"{a.name} {l.a.port} - {b.name} {l.b.port}"
        status = t.link_status(l.id)
        if status == WRONG_CABLE:
            add("cable", f"Wrong cable type on {label}", l.id, a.id, b.id)
        elif status == DOWN:
            add("link-down", f"Link down: {label}", l.id)
        if a.kind in SWITCHES and b.kind in SWITCHES:
            x, y = l2.iface_of(a, l.a.port), l2.iface_of(b, l.b.port)
            if "routed" in (x.mode, y.mode):
                continue
            if x.mode != y.mode:
                add("trunk-mismatch", f"Access/trunk mismatch on {label}", l.id)
            elif x.mode == "access" and x.vlan != y.vlan:
                add("vlan-mismatch", f"VLAN {x.vlan} meets VLAN {y.vlan} on {label}", l.id)
            elif x.mode == "trunk" and x.native != y.native:
                add("native-mismatch", f"Native VLAN {x.native} vs {y.native} on {label}", l.id)
    edges = l2.switch_edges(t)
    unprotected = [l for l in edges if not (t.devices[l.a.device_id].config.stp
                                            and t.devices[l.b.device_id].config.stp)]
    if has_cycle(edges):
        add("loop-l2" if unprotected else "loop-stp", "The switches form a physical loop",
            *[l.id for l in edges])


def _layer3(t, sim, add):
    routers = [d for d in t.devices.values() if d.kind in ROUTING]
    # Real destinations only: one address per connected subnet plus every configured address.
    probes = {e.network.network_address + (1 if e.network.num_addresses > 2 else 0): e.network
              for d in routers for e in sim.routes(d.id) if e.source == "connected"}
    probes.update({ip.ip: ip.network for d in t.devices for _, ip in sim.addresses(d)})
    reported = set()
    for probe, network in sorted(probes.items(), key=str):
        for start in routers:
            node, path = start.id, []
            while node not in path:
                path.append(node)
                entry = sim.lookup(node, probe)
                if entry is None or entry.via is None:
                    break
                node = sim.owner_of(entry.via)
                if node is None:
                    break
            else:
                cycle = frozenset(path[path.index(node):])
                if cycle not in reported:
                    reported.add(cycle)
                    add("loop-l3", f"Routing loop for {network}: " + " > ".join(sim.name(i) for i in path), *cycle)


def _design(t, sim, groups, add):
    graph = device_graph(t)
    points, bridges = cut_points(graph)
    for p in points:
        add("spof-device", f"{t.devices[p].name} is a single point of failure", p)
    for link_id in bridges:
        l = t.links[link_id]
        a, b = l.a.device_id, l.b.device_id
        behind = [[t.links[x].bandwidth_mbps for _, x in graph[n] if x != link_id] for n in (a, b)]
        if all(behind) and l.bandwidth_mbps * 4 <= min(max(s) for s in behind):
            add("bottleneck", f"Slow link between {t.devices[a].name} and {t.devices[b].name} "
                f"({l.bandwidth_mbps:g} Mbps)", link_id)
        if len(graph[a]) > 1 and len(graph[b]) > 1:
            add("spof-link", f"Only one path: {t.devices[a].name} - {t.devices[b].name}", link_id)
    hosts_total = sum(d.kind in HOSTS for d in t.devices.values())
    for group in groups:
        kinds = Counter(t.devices[d].kind for d in {d for d, _, _ in group})
        ids = {d for d, _, _ in group}
        hosts = sum(n for k, n in kinds.items() if k in HOSTS)
        if hosts > LARGE_DOMAIN:
            add("big-domain", f"A broadcast domain holds {hosts} hosts", *ids)
        clients = hosts - kinds["server"]
        if kinds["server"] and clients:
            add("servers", "Servers and clients share one segment", *ids)
        if hosts >= 6 and hosts == hosts_total:
            add("flat", f"All {hosts} hosts are in one flat network", *ids)


def _security(t, sim, add):
    graph = device_graph(t)
    for cloud in (d for d in t.devices.values() if d.kind == "cloud"):
        seen, queue = {cloud.id}, [cloud.id]
        exposed = None
        while queue and exposed is None:
            parent = queue.pop()
            for other, _ in graph[parent]:
                if other in seen:
                    continue
                seen.add(other)
                kind = t.devices[other].kind
                if kind in HOSTS:
                    if parent != cloud.id:  # a host cabled straight to the cloud is on the Internet
                        exposed = other
                elif kind != "firewall":
                    queue.append(other)
        if exposed:
            add("no-firewall", f"{t.devices[exposed].name} is reachable from {cloud.name} without a firewall",
                cloud.id, exposed)
    for d in t.devices.values():
        for name, rules in d.config.acls.items():
            for i, r in enumerate(rules):
                if (r.action, r.proto, r.src, r.dst) == ("permit", "ip", "any", "any") and i == 0:
                    add("any-any", f"{d.name} {name}: the first rule permits everything", d.id)
                if any(_covers(prior, r) for prior in rules[:i]):
                    add("shadowed", f"{d.name} {name}: rule {i + 1} ({rule_text(r)}) never matches", d.id)
        vlan1 = d.config.interfaces.get("Vlan1")
        if d.kind in SWITCHES and vlan1 and vlan1.ip:
            add("mgmt-vlan", f"{d.name} is managed on VLAN 1", d.id)


def _covers(first, second) -> bool:
    def inside(outer, inner):
        if outer == "any":
            return True
        if inner == "any":
            return False
        a, b = ipaddress.ip_network(outer), ipaddress.ip_network(inner)
        return a.version == b.version and b.subnet_of(a)

    return (first.proto in ("ip", second.proto) and first.port in ("any", second.port)
            and inside(first.src, second.src) and inside(first.dst, second.dst))


def host_ids(sim: Sim) -> list[str]:
    return [d.id for d in sim.t.devices.values()
            if d.kind in HOSTS and (sim.addresses(d.id) or any(i.dhcp for i in d.config.interfaces.values()))]


def reachability(topology: Topology, limit: int = MATRIX_LIMIT, progress=None) -> tuple[list, dict]:
    """Ping every ordered host pair. Returns host ids and {(source, destination): Result}."""
    base = Sim(topology)
    hosts = host_ids(base)[:limit]
    for h in hosts:
        base.ensure_lease(h)
    leases = {k: v for k, v in base.tables.items() if k[1] in ("lease", "dhcp")}
    shared = base.shared()
    matrix = {}
    for index, source in enumerate(hosts):
        if progress:
            progress(index / len(hosts))
        for target in hosts:
            if source != target:
                sim = Sim(topology, leases, shared)
                matrix[(source, target)] = sim.run("ping", source, topology.devices[target].name)
    return hosts, matrix


def subnet_usage(sim: Sim) -> list[tuple]:
    used: dict = {}
    for d in sim.t.devices:
        for _, ip in sim.addresses(d):
            if ip.version == 4:
                used.setdefault(ip.network, set()).add(ip.ip)
    return [(str(n), len(a), max(0, (n.num_addresses - 2 if n.prefixlen < 31 else n.num_addresses) - len(a)))
            for n, a in sorted(used.items(), key=lambda x: (x[0].network_address, x[0].prefixlen))]


@dataclass
class Report:
    findings: list
    stats: list  # (label, value)
    subnets: list
    hosts: list
    matrix: dict  # (source name, destination name) -> bool


def analyze(topology: Topology, matrix: bool = True, progress=None) -> Report:
    sim = Sim(topology)
    for d in topology.devices.values():
        if d.kind in HOSTS:
            sim.ensure_lease(d.id)
    findings: list = []

    def add(code, title, *objects):
        findings.append(make(code, title, *objects))

    groups = domains(sim)
    _addressing(topology, sim, groups, add)
    _layer2(topology, sim, add)
    _layer3(topology, sim, add)
    _design(topology, sim, groups, add)
    _security(topology, sim, add)
    hosts, results = reachability(topology, progress=progress) if matrix else ([], {})
    names = {i: d.name for i, d in topology.devices.items()}
    natted = [ip.network for d in topology.devices for n, ip in sim.addresses(d)
              if l2.iface_of(topology.devices[d], n).nat == "inside"]

    def hidden(device_id):
        return any(ip.version == n.version and ip.ip in n for _, ip in sim.addresses(device_id) for n in natted)

    for (a, b), result in results.items():
        if hidden(b) and not hidden(a):
            continue  # NAT intentionally blocks connections started from outside
        if not result.ok and (a < b or results[(b, a)].ok):
            back = results[(b, a)]
            code = "no-return" if result.failure.device != names[a] and "route" in result.failure.reason else "unreachable"
            code = "filtered" if "ACL" in result.failure.reason else code
            suffix = "" if back.ok else " (both directions)"
            add(code, f"{names[a]} cannot reach {names[b]}{suffix}: {result.failure.reason}", a, b)
    findings.sort(key=lambda f: (SEVERITY.index(f.severity), f.code, f.title))
    stats = [("Devices", len(topology.devices)), ("Links", len(topology.links)),
             ("Broadcast domains", len(_all_broadcast_domains(topology, sim))),
             ("Collision domains", collision_domains(topology)),
             *((f"{k} count", v) for k, v in sorted(Counter(d.kind for d in topology.devices.values()).items()))]
    return Report(findings, stats, subnet_usage(sim), [names[h] for h in hosts],
                  {(names[a], names[b]): r.ok for (a, b), r in results.items()})


def _all_broadcast_domains(topology, sim) -> list:
    """Flood from every end interface (hosts, routers, SVIs) whether or not it is addressed."""
    seen, found = set(), []
    for d in topology.devices.values():
        if d.kind in l2.BRIDGES - SWITCHES:
            continue
        names = {l_end.port for l in topology.links_of(d.id) for l_end in (l.a, l.b) if l_end.device_id == d.id}
        if d.kind in SWITCHES:
            names = {f"Vlan{v}" for p in names if (v := _access_vlan(d, p))}
        else:
            names |= {n for n in d.config.interfaces if "." in n}
        for name in names:
            if (d.id, name) not in seen and sim.iface_up(d, name):
                members = [(d.id, name), *l2.segment(topology, sim.blocked, d.id, name)]
                if d.kind not in SWITCHES or not any(m in seen for m in members):
                    if not (d.kind in SWITCHES and len(members) == 1):
                        found.append(members)
                seen.update(members)
    return found


def _access_vlan(device, port):
    iface = l2.iface_of(device, port)
    return iface.vlan if iface.mode == "access" else 0


def path_between(topology: Topology, source: str, target: str) -> list[str]:
    """Human-readable comparison of the cabled path and the path packets take."""
    graph = device_graph(topology)
    previous = {source: None}
    queue = [source]
    for node in queue:
        for other, _ in graph[node]:
            if other not in previous:
                previous[other] = node
                queue.append(other)
    name = lambda i: topology.devices[i].name
    if target not in previous:
        return ["There is no working physical path between these devices."]
    path = [target]
    while previous[path[-1]]:
        path.append(previous[path[-1]])
    lines = ["Shortest cabled path: " + " > ".join(map(name, reversed(path)))]
    points, _ = cut_points(graph)
    critical = [name(p) for p in path[1:-1] if p in points]
    lines.append("Single points of failure on it: " + (", ".join(critical) or "none"))
    result = Sim(topology).run("ping", source, name(target))
    travelled = [e for e in result.events
                 if e.kind == "tx" and e.layers.get("ICMP", {}).get("Type") == "echo request"]
    if travelled:
        route = [name(travelled[0].device), *(name(e.peer) for e in travelled)]
        lines.append("Frames of a ping travel: " + " > ".join(route))
    lines.append("Ping: success" if result.ok else str(result.failure))
    return lines
