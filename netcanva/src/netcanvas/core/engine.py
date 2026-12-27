"""Deterministic packet simulator. It records what happens; it never touches a real network.

Simplifications: one spanning tree for all VLANs, no timers or aging, OSPF computed instantly,
TCP reduced to handshake, request and response, DHCP without lease expiry.
"""
import heapq
import ipaddress
from collections import deque
from dataclasses import dataclass, field, replace
from itertools import count

from . import l2
from .fields import ROUTING, SWITCHES, interface_names, rule_text
from .topology import DOWN, WRONG_CABLE, Topology

MAX_EVENTS = 1500
BROADCAST = "ff:ff:ff:ff:ff:ff"
ADMIN = {"connected": 0, "static": 1, "default": 1, "ospf": 110}


class Storm(Exception):
    pass


@dataclass
class Packet:
    id: int
    proto: str  # arp, icmp, udp, tcp
    src: str
    dst: str
    ttl: int = 64
    sport: int = 0
    dport: int = 0
    kind: str = ""
    data: dict = field(default_factory=dict)


@dataclass
class Event:
    kind: str  # tx, info, deliver, drop
    device: str
    title: str
    text: str = ""
    peer: str = ""
    link: str = ""
    layers: dict = field(default_factory=dict)
    changed: tuple = ()
    deltas: tuple = ()
    packet: int = 0


@dataclass
class Failure:
    device: str
    layer: int
    reason: str
    fix: str

    def __str__(self):
        return f"Failed at {self.device}, layer {self.layer}: {self.reason} Fix: {self.fix}"


@dataclass
class Result:
    ok: bool
    lines: list
    failure: Failure | None
    events: list
    initial: dict
    tables: dict


@dataclass
class Entry:
    network: object
    via: object
    iface: str
    source: str
    cost: int = 0


def _copy(tables):
    return {k: dict(v) for k, v in tables.items()}


class Sim:
    def __init__(self, topology: Topology, tables: dict | None = None, shared=None):
        self.t = topology
        self.tables = _copy(tables or {})
        if shared:  # reuse expensive results across many runs on the same topology
            self.blocked, self._ospf = shared
        else:
            self.blocked, self._ospf = l2.spanning_tree(topology)[0], None
        self._cache: dict = {}  # addresses and routes; only a lease change can alter them
        self._ids = count(1)
        self._ident = count(1)
        self._reset()

    def shared(self):
        return self.blocked, self.ospf_routes()

    def _reset(self):
        self.events: list[Event] = []
        self.failure = None
        self.inbox: list = []
        self._seen: dict = {}
        self._deltas: list = []
        self._note = None

    # ---- bookkeeping
    def name(self, device_id):
        return self.t.devices[device_id].name

    def emit(self, kind, device, title, text="", peer="", link="", layers=None, packet=0):
        if len(self.events) >= MAX_EVENTS:
            raise Storm
        layers = layers or {}
        changed = []
        if packet and layers:
            before = self._seen.get(packet, {})
            changed = [f"{layer}.{k}" for layer, values in layers.items() for k, v in values.items()
                       if layer in before and before[layer].get(k) != v]
            self._seen[packet] = layers
        self.events.append(Event(kind, device, title, text, peer, link, layers, tuple(changed),
                                 tuple(self._deltas), packet))
        self._deltas = []

    def put(self, device, table, key, row):
        rows = self.tables.setdefault((device, table), {})
        if rows.get(key) != row:
            rows[key] = row
            if table == "lease":
                self._cache.clear()
            self._deltas.append((device, table, key, row))

    def fail(self, device_id, layer, reason, fix):
        if self.failure is None:
            self.failure = Failure(self.name(device_id), layer, reason, fix)
        self.emit("drop", device_id, "Dropped", f"{reason} {fix}")

    # ---- addressing
    def iface_up(self, device, name):
        if not l2.iface_of(device, name).enabled:
            return False
        if device.kind in SWITCHES and name.startswith("Vlan"):
            return any(self.t.port_up(device.id, p) for p, _ in l2.origins(self.t, device, name))
        return self.t.port_up(device.id, name.split(".")[0])

    def addresses(self, device_id) -> list:
        """[(interface name, ip interface)] for every working, addressed interface."""
        if (cached := self._cache.get(("a", device_id))) is not None:
            return cached
        device = self.t.devices[device_id]
        found = []
        for name, iface in device.config.interfaces.items():
            if device.kind in SWITCHES and iface.mode != "routed" and not name.startswith("Vlan"):
                continue
            if not self.iface_up(device, name):
                continue
            lease = self.tables.get((device_id, "lease"), {}).get(name)
            ip4 = (lease[0] if lease else "") if iface.dhcp else iface.ip
            found.extend((name, ipaddress.ip_interface(a)) for a in (ip4, iface.ip6) if a)
        self._cache[("a", device_id)] = found
        return found

    def owner_of(self, ip):
        """The device whose working interface holds this address."""
        owners = self._cache.get("owners")
        if owners is None:
            owners = self._cache["owners"] = {i.ip: d for d in reversed(list(self.t.devices))
                                              for _, i in self.addresses(d)}
        return owners.get(ip)

    def first_address(self, device_id, version=None):
        return next((i.ip for _, i in self.addresses(device_id) if version in (None, i.version)), None)

    def routes(self, device_id) -> list[Entry]:
        if (cached := self._cache.get(("r", device_id))) is not None:
            return cached
        device = self.t.devices[device_id]
        connected = self.addresses(device_id)
        table = [Entry(i.network, None, n, "connected") for n, i in connected]

        def egress(via):
            return next((n for n, i in connected if via.version == i.version and via in i.network), None)

        if device.kind in ROUTING:
            for r in device.config.routes:
                via = ipaddress.ip_address(r.via)
                if name := egress(via):
                    table.append(Entry(ipaddress.ip_network(r.network), via, name, "static"))
            table.extend(self.ospf_routes().get(device_id, []))
        else:
            gateways = [(device.config.gateway, "0.0.0.0/0"), (device.config.gateway6, "::/0")]
            for name, _ in connected:
                lease = self.tables.get((device_id, "lease"), {}).get(name)
                if lease and lease[1]:
                    gateways.insert(0, (lease[1], "0.0.0.0/0"))
            for gateway, everything in gateways:
                if gateway and (name := egress(ipaddress.ip_address(gateway))):
                    table.append(Entry(ipaddress.ip_network(everything), ipaddress.ip_address(gateway),
                                       name, "default"))
        self._cache[("r", device_id)] = table
        return table

    def lookup(self, device_id, destination):
        """Longest prefix match, then administrative distance, then cost."""
        matches = [e for e in self.routes(device_id)
                   if e.network.version == destination.version and destination in e.network]
        return min(matches, key=lambda e: (-e.network.prefixlen, ADMIN[e.source], e.cost), default=None)

    def ospf_routes(self) -> dict:
        if self._ospf is not None:
            return self._ospf
        self._ospf = {}
        routers = [d for d in self.t.devices.values() if d.kind in ROUTING and d.config.ospf]
        ids = {d.id for d in routers}
        neighbours: dict = {d.id: [] for d in routers}
        nets: dict = {}
        for d in routers:
            nets[d.id] = []
            for name, ip in self.addresses(d.id):
                nets[d.id].append(ip.network)
                port = name.split(".")[0]
                link = self.t.link_at(d.id, port)
                cost = max(1, round(1000 / link.bandwidth_mbps)) if link else 1
                for other, other_name in l2.segment(self.t, self.blocked, d.id, name):
                    if other not in ids:
                        continue
                    for n2, ip2 in self.addresses(other):
                        if n2 == other_name and ip2.version == ip.version and ip2.ip in ip.network:
                            neighbours[d.id].append((other, cost, name, ip2.ip))
            if any(r.network in ("0.0.0.0/0", "::/0") for r in d.config.routes):
                nets[d.id].append(ipaddress.ip_network("0.0.0.0/0"))
        for source in ids:
            best = {source: 0}
            queue = [(0, source, None)]
            done, learned = set(), {}
            while queue:
                cost, node, first = heapq.heappop(queue)
                if node in done:
                    continue
                done.add(node)
                if first:
                    for net in nets[node]:
                        if net not in nets[source] and net not in learned:
                            learned[net] = Entry(net, first[1], first[0], "ospf", cost)
                for other, step, iface, ip in neighbours[node]:
                    if cost + step < best.get(other, float("inf")):
                        best[other] = cost + step
                        heapq.heappush(queue, (cost + step, other, first or (iface, ip)))
            self._ospf[source] = list(learned.values())
        return self._ospf

    # ---- headers
    def _layers(self, packet, src_mac, dst_mac, tag):
        v6 = ":" in packet.src
        ethernet = {"Source MAC": src_mac, "Destination MAC": dst_mac,
                    "EtherType": "IPv6" if v6 else "ARP" if packet.proto == "arp" else "IPv4",
                    "802.1Q VLAN": str(tag) if tag else "untagged"}
        layers = {"Ethernet": ethernet}
        if packet.proto == "arp":
            layers["NDP" if v6 else "ARP"] = {
                "Operation": packet.kind, "Sender IP": packet.src, "Sender MAC": packet.data["mac"],
                "Target IP": packet.dst}
            return layers
        layers["IPv6" if v6 else "IPv4"] = {
            "Source IP": packet.src, "Destination IP": packet.dst,
            "Hop limit" if v6 else "TTL": str(packet.ttl),
            "Protocol": "ICMPv6" if v6 and packet.proto == "icmp" else packet.proto.upper()}
        if packet.proto == "icmp":
            layers["ICMP"] = {"Type": packet.kind, "Identifier": str(packet.sport)}
        else:
            header = {"Source port": str(packet.sport), "Destination port": str(packet.dport)}
            if packet.proto == "tcp":
                header["Flags"] = packet.data.get("flags", "PSH ACK")
            layers[packet.proto.upper()] = header
            if app := packet.data.get("app"):
                layers[app] = {"Message": packet.kind, **packet.data.get("fields", {})}
        return layers

    # ---- layer 2
    def frame(self, device_id, name, dst_mac, packet) -> list:
        """Send one frame and return the [(device, interface)] that accept it."""
        device = self.t.devices[device_id]
        src_mac = l2.mac_of(device, name)
        starts = l2.origins(self.t, device, name)
        if device.kind in SWITCHES and name.startswith("Vlan") and dst_mac != BROADCAST:
            vlan = int(name[4:])
            known = self.tables.get((device_id, "mac"), {}).get((vlan, dst_mac))
            starts = [s for s in starts if s[0] == known] or starts
        queue = deque((device_id, p, t) for p, t in starts)
        accepted: dict = {}
        while queue:
            sender, port, tag = queue.popleft()
            link = self.t.link_at(sender, port)
            if not self.t.port_up(sender, port):
                if len(starts) == 1 and sender == device_id:
                    self._note = (sender, 1, f"Port {port} is not connected or the link is down.",
                                  "Connect the correct cable and bring the link up.")
                continue
            if (sender, port) in self.blocked:
                continue
            end = self.t.peer(sender, port)
            layers = self._layers(packet, src_mac, dst_mac, tag)
            title = f"{packet.proto.upper()} {packet.kind or packet.data.get('flags', '')}".strip()
            self.emit("tx", sender, title, f"{self.name(sender)} {port} to {self.name(end.device_id)} {end.port}",
                      end.device_id, link.id, layers, packet.id)
            if (end.device_id, end.port) in self.blocked:
                self.emit("info", end.device_id, "Blocked by STP",
                          f"{end.port} is blocking to prevent a loop, so the frame is discarded.")
                continue
            other = self.t.devices[end.device_id]
            local, vlan, outs, reason = l2.arrive(self.t, other, end.port, tag)
            if reason:
                self._note = (other.id, 2, reason, "Make the VLAN settings match on both ends of the link.")
                self.emit("info", other.id, "VLAN filter", reason)
                continue
            if vlan is not None:
                self.put(other.id, "mac", (vlan, src_mac), end.port)
                known = self.tables.get((other.id, "mac"), {}).get((vlan, dst_mac))
                if dst_mac != BROADCAST and known:
                    outs = [o for o in outs if o[0] == known]
            if local and local in other.config.interfaces and other.config.interfaces[local].enabled \
                    and dst_mac in (BROADCAST, l2.mac_of(other, local)) and other.id != device_id:
                accepted[(other.id, local)] = True
                if dst_mac != BROADCAST:
                    continue
            queue.extend((other.id, p, t) for p, t in outs)
        return list(accepted)

    def resolve_mac(self, device_id, name, ip, own_ip):
        cached = self.tables.get((device_id, "arp"), {}).get(str(ip))
        if cached and cached[1] == name:
            return cached[0]
        device = self.t.devices[device_id]
        my_mac = l2.mac_of(device, name)
        request = Packet(next(self._ids), "arp", str(own_ip), str(ip), kind="request", data={"mac": my_mac})
        for other, other_name in self.frame(device_id, name, BROADCAST, request):
            if not any(n == other_name and i.ip == ip for n, i in self.addresses(other)):
                continue
            mac = l2.mac_of(self.t.devices[other], other_name)
            self.put(other, "arp", str(own_ip), (my_mac, other_name))
            reply = Packet(next(self._ids), "arp", str(ip), str(own_ip), kind="reply", data={"mac": mac})
            if (device_id, name) in self.frame(other, other_name, my_mac, reply):
                self.put(device_id, "arp", str(ip), (mac, name))
                self.emit("info", device_id, "Address resolved", f"{ip} is at {mac}.")
                return mac
        return None

    # ---- layer 3
    def _why_no_route(self, device_id, destination):
        device = self.t.devices[device_id]
        for name, iface in device.config.interfaces.items():
            addressed = iface.ip or iface.ip6 or iface.dhcp
            if not addressed or self.iface_up(device, name):
                continue
            link = self.t.link_at(device_id, name.split(".")[0])
            state = self.t.link_status(link.id) if link else None
            if not iface.enabled:
                return 1, f"Interface {name} is disabled.", "Enable the interface."
            if state == WRONG_CABLE:
                return 1, f"The cable on {name} is the wrong type.", "Swap straight-through and crossover."
            if state == DOWN:
                return 1, f"The link on {name} is down.", "Select the cable and bring it up."
            return 1, f"Interface {name} has no working connection.", "Connect a cable to it."
        if not self.addresses(device_id):
            return 3, "No IP address is configured.", "Set an address and prefix in the inspector, or use DHCP."
        if device.kind in ROUTING:
            return 3, f"No route to {destination}.", "Add a static route or enable OSPF on the routers."
        if device.config.gateway or device.config.gateway6:
            return 3, "The default gateway is not inside the local subnet.", "Use a gateway in your own subnet."
        return 3, f"{destination} is outside the subnet and no default gateway is set.", "Set the default gateway."

    def _owner_down(self, ip):
        """Explain an unanswered address request when the owner exists but its interface is not working."""
        for device in self.t.devices.values():
            for name, iface in device.config.interfaces.items():
                configured = [a.split("/")[0] for a in (iface.ip, iface.ip6) if a]
                if str(ip) in configured and not self.iface_up(device, name):
                    why = "is disabled" if not iface.enabled else "has no working connection"
                    return device.id, 1, f"Interface {name}, which owns {ip}, {why}.", "Enable it and check its cable."
        return None

    def permitted(self, device_id, list_name, packet) -> bool:
        if not list_name:
            return True
        rules = self.t.devices[device_id].config.acls.get(list_name)
        if rules is None:
            return True  # an undefined list filters nothing, as on real routers
        src, dst = ipaddress.ip_address(packet.src), ipaddress.ip_address(packet.dst)

        def covers(target, ip):
            return target == "any" or ip.version == (net := ipaddress.ip_network(target)).version and ip in net

        for number, r in enumerate(rules, 1):
            if (r.proto in ("ip", packet.proto) and covers(r.src, src) and covers(r.dst, dst)
                    and r.port in ("any", str(packet.dport))):
                self.emit("info", device_id, f"ACL {list_name} rule {number}", rule_text(r))
                return r.action == "permit"
        self.emit("info", device_id, f"ACL {list_name}", "No rule matched: implicit deny.")
        return False

    def send(self, device_id, packet, arrived_on=None):
        """Route a packet out of a device (arrived_on set means it is being forwarded)."""
        device = self.t.devices[device_id]
        destination = ipaddress.ip_address(packet.dst)
        if any(i.ip == destination for _, i in self.addresses(device_id)):
            self.deliver(device_id, packet)
            return
        entry = self.lookup(device_id, destination)
        if entry is None:
            self.fail(device_id, *self._why_no_route(device_id, destination))
            return
        own = next(i.ip for n, i in self.addresses(device_id) if n == entry.iface and i.version == destination.version)
        if arrived_on:
            outside = l2.iface_of(device, entry.iface)
            if l2.iface_of(device, arrived_on).nat == "inside" and outside.nat == "outside":
                packet = self._nat_out(device, packet, own)
            if not self.permitted(device_id, outside.acl_out, packet):
                self.fail(device_id, 3, f"Outbound ACL {outside.acl_out} denied the packet.",
                          "Add a permit rule above the matching deny.")
                return
            if device.kind == "firewall":
                self.put(device_id, "session", (packet.proto, packet.dst, packet.dport, packet.src, packet.sport), True)
        next_hop = entry.via or destination
        mac = self.resolve_mac(device_id, entry.iface, next_hop, own)
        if mac is None:
            down = self._owner_down(next_hop)
            where, layer, reason, fix = self._note or down or (
                device_id, 2, f"Nothing answered the address request for {next_hop}.",
                "Check that the address exists and is in the same VLAN and subnet.")
            self.fail(where, layer, reason, fix)
            return
        receivers = self.frame(device_id, entry.iface, mac, packet)
        if not receivers:
            self.fail(device_id, 2, f"The frame for {next_hop} was not delivered.",
                      "Check the VLANs and links on the path.")
        for other, name in receivers[:1]:
            self.receive(other, name, replace(packet, data=dict(packet.data)))

    def _nat_out(self, device, packet, public):
        static = device.config.static_nat.get(packet.src)
        if static:
            return replace(packet, src=static)
        table = self.tables.get((device.id, "nat"), {})
        inside = (packet.src, packet.sport)
        port = next((k[1] for k, v in table.items() if k[0] == packet.proto and v[:2] == inside), None)
        if port is None:
            port = packet.sport
            while (packet.proto, port) in table:
                port += 1000
            self.put(device.id, "nat", (packet.proto, port), (*inside, str(public)))
        return replace(packet, src=str(public), sport=port)

    def _nat_in(self, device, packet):
        for inside, public in device.config.static_nat.items():
            if packet.dst == public:
                return replace(packet, dst=inside)
        # ICMP replies and errors carry the identifier, which is the translated "port".
        port = packet.sport if packet.proto == "icmp" else packet.dport
        row = self.tables.get((device.id, "nat"), {}).get((packet.proto, port))
        if row is None or row[2] != packet.dst:
            return packet
        if packet.proto == "icmp":
            return replace(packet, dst=row[0], sport=row[1], dport=row[1])
        return replace(packet, dst=row[0], dport=row[1])

    def receive(self, device_id, name, packet):
        device = self.t.devices[device_id]
        iface = l2.iface_of(device, name)
        session = (device.kind == "firewall" and
                   (packet.proto, packet.src, packet.sport, packet.dst, packet.dport)
                   in self.tables.get((device_id, "session"), {}))
        error = packet.kind == "time exceeded"
        if not session and not (error and device.kind == "firewall") and not self.permitted(device_id, iface.acl_in, packet):
            self.fail(device_id, 3, f"Inbound ACL {iface.acl_in} denied the packet on {name}.",
                      "Add a permit rule above the matching deny.")
            return
        if iface.nat == "outside":
            packet = self._nat_in(device, packet)
        if any(str(i.ip) == packet.dst for _, i in self.addresses(device_id)):
            self.deliver(device_id, packet)
        elif device.kind not in ROUTING:
            self.emit("drop", device_id, "Not for me", f"{device.name} does not forward packets.")
        elif packet.ttl <= 1:
            self.emit("drop", device_id, "TTL expired", "The hop limit reached zero.")
            source = next((i.ip for n, i in self.addresses(device_id)
                           if n == name and i.version == ipaddress.ip_address(packet.src).version), None)
            if source and packet.kind != "time exceeded":
                self.send(device_id, Packet(next(self._ids), "icmp", str(source), packet.src,
                                            sport=packet.sport, dport=packet.sport, kind="time exceeded"))
        else:
            self.send(device_id, replace(packet, ttl=packet.ttl - 1), name)

    # ---- applications
    def deliver(self, device_id, packet):
        device = self.t.devices[device_id]
        self.inbox.append((device_id, packet))
        self.emit("deliver", device_id, "Received", f"{device.name} accepted {packet.proto.upper()} {packet.kind or packet.data.get('flags', '')}.")

        def answer(kind, **data):
            self.send(device_id, Packet(next(self._ids), packet.proto, packet.dst, packet.src,
                                        sport=packet.dport if packet.proto != "icmp" else packet.sport,
                                        dport=packet.sport, kind=kind, data=data))

        if packet.proto == "icmp" and packet.kind == "echo request":
            answer("echo reply")
        elif packet.proto == "udp" and packet.dport == 53:
            if not device.config.records:
                self.fail(device_id, 7, "This device is not running a DNS service.",
                          "Add DNS records to the server, or point the client at the right DNS server.")
                return
            value = device.config.records.get(packet.data["name"])
            answer("response", app="DNS", fields={"Name": packet.data["name"], "Address": value or "NXDOMAIN"},
                   value=value)
        elif packet.proto == "tcp" and packet.dport == 80:
            flags = packet.data.get("flags")
            if flags == "SYN":
                answer("", flags="SYN ACK" if device.config.http else "RST")
            elif packet.kind == "GET /":
                answer("200 OK", app="HTTP", fields={"Server": device.name})

    def _got(self, device_id, predicate):
        return next((p for d, p in self.inbox if d == device_id and predicate(p)), None)

    def ensure_lease(self, device_id):
        device = self.t.devices[device_id]
        for name, iface in device.config.interfaces.items():
            if iface.dhcp and self.iface_up(device, name) \
                    and name not in self.tables.get((device_id, "lease"), {}):
                self._dhcp(device_id, name)

    def _dhcp(self, device_id, name):
        client = self.t.devices[device_id]
        mac = l2.mac_of(client, name)

        def dhcp(src, dst, kind, address=""):
            return Packet(next(self._ids), "udp", src, dst, sport=68, dport=67, kind=kind,
                          data={"app": "DHCP", "fields": {"Client MAC": mac, "Offered address": address or "-"}})

        for server_id, server_name in self.frame(device_id, name, BROADCAST,
                                                 dhcp("0.0.0.0", "255.255.255.255", "Discover")):
            server = self.t.devices[server_id]
            mine = next((i for n, i in self.addresses(server_id) if n == server_name and i.version == 4), None)
            helper = l2.iface_of(server, server_name).helper
            relay = None
            if helper and mine:
                target = self.owner_of(ipaddress.ip_address(helper))
                if target is None or self.lookup(server_id, ipaddress.ip_address(helper)) is None:
                    self.fail(server_id, 3, f"The DHCP relay cannot reach {helper}.", "Fix the helper address or routing.")
                    continue
                before = len(self.inbox)
                self.send(server_id, dhcp(str(mine.ip), helper, "Discover (relayed)"))
                if len(self.inbox) == before:
                    continue
                relay, server = (server_id, server_name), self.t.devices[target]
            subnet = mine.network if mine else None
            pool = next((p for p in server.config.pools
                         if subnet and ipaddress.ip_address(p.start) in subnet), None)
            if pool is None:
                continue
            address = self._allocate(server, pool, mac)
            if address is None:
                self.fail(server.id, 7, f"Pool {pool.name} has no free address.", "Enlarge the pool.")
                return
            sender, out = relay or (server_id, server_name)
            source = str(mine.ip)
            for kind, to_client in (("Offer", True), ("Request", False), ("Ack", True)):
                if to_client:
                    self.frame(sender, out, mac, dhcp(source, address, kind, address))
                else:
                    self.frame(device_id, name, BROADCAST, dhcp("0.0.0.0", "255.255.255.255", kind, address))
            prefix = ipaddress.ip_network(pool.network).prefixlen
            self.put(server.id, "dhcp", address, (mac, client.name))
            self.put(device_id, "lease", name, (f"{address}/{prefix}", pool.gateway, pool.dns))
            self.emit("info", device_id, "Lease obtained", f"{address}/{prefix} on {name}.")
            return
        self.fail(device_id, 7, "No DHCP server answered.",
                  "Add a pool in this subnet, or set a helper address on the gateway.")

    def _allocate(self, server, pool, mac):
        leases = self.tables.get((server.id, "dhcp"), {})
        existing = next((a for a, row in leases.items() if row[0] == mac), None)
        if existing:
            return existing
        used = set(leases)
        for d in self.t.devices:
            used.update(str(i.ip) for _, i in self.addresses(d))
        address = ipaddress.ip_address(pool.start)
        while address <= ipaddress.ip_address(pool.end):
            if str(address) not in used:
                return str(address)
            address += 1
        return None

    def _resolve(self, device_id, target):
        """Turn an IP, a device name or a DNS name into an address."""
        try:
            return ipaddress.ip_address(target)
        except ValueError:
            pass
        other = self.t.find(target)
        if other:
            self.ensure_lease(other.id)
            address = self.first_address(other.id, 4) or self.first_address(other.id, 6)
            if address is None:
                self.fail(other.id, *self._why_no_route(other.id, "any host"))
            return address
        return self._dns(device_id, target.lower())

    def _dns(self, device_id, hostname):
        device = self.t.devices[device_id]
        leases = self.tables.get((device_id, "lease"), {}).values()
        server = next((l[2] for l in leases if l[2]), "") or device.config.dns
        if not server:
            self.fail(device_id, 7, f"Cannot resolve '{hostname}': no DNS server is configured.",
                      "Set the DNS server.")
            return None
        source = self.first_address(device_id, ipaddress.ip_address(server).version)
        if source is None:
            self.fail(device_id, *self._why_no_route(device_id, server))
            return None
        sport = 49152 + next(self._ident)
        self.send(device_id, Packet(next(self._ids), "udp", str(source), server, sport=sport, dport=53,
                                    kind="query", data={"app": "DNS", "fields": {"Name": hostname},
                                                        "name": hostname}))
        reply = self._got(device_id, lambda p: p.proto == "udp" and p.dport == sport)
        if reply is None:
            return None
        if not reply.data.get("value"):
            self.fail(device_id, 7, f"The DNS server has no record for '{hostname}'.", "Add the record.")
            return None
        return ipaddress.ip_address(reply.data["value"])

    def _source_for(self, device_id, destination):
        entry = self.lookup(device_id, destination)
        if entry is None:
            own = next((i.ip for _, i in self.addresses(device_id) if i.ip == destination), None)
            if own is not None:
                return own
            self.fail(device_id, *self._why_no_route(device_id, destination))
            return None
        return next(i.ip for n, i in self.addresses(device_id) if n == entry.iface and i.version == destination.version)

    # ---- public operations
    def run(self, action: str, device_id: str, target: str = "") -> Result:
        self._reset()
        initial = _copy(self.tables)
        lines: list[str] = []
        ok = False
        try:
            ok = getattr(self, f"_do_{action}")(device_id, target.strip(), lines)
        except Storm:
            self.failure = Failure(self.name(device_id), 2, "Too many frames: a broadcast storm.",
                                   "Enable spanning tree or remove the redundant cable.")
        except RecursionError:
            self.failure = Failure(self.name(device_id), 3, "The packet kept looping.", "Check the routes.")
        if not ok and self.failure is None:
            self.failure = Failure(self.name(device_id), 3, "No reply came back.",
                                   "Check the return route, ACLs and the target.")
        if ok:
            self.failure = None
        else:
            lines.append(str(self.failure))
        if self._deltas:
            self.events.append(Event("info", device_id, "Tables updated", deltas=tuple(self._deltas)))
        return Result(ok, lines, self.failure, self.events, initial, _copy(self.tables))

    def _prepare(self, device_id, target, lines):
        self.ensure_lease(device_id)
        if not target:
            self.failure = Failure(self.name(device_id), 7, "No target was given.", "Enter an address or name.")
            return None
        return self._resolve(device_id, target)

    def _echo(self, device_id, destination, ttl):
        source = self._source_for(device_id, destination)
        if source is None:
            return None
        ident = next(self._ident)
        self.send(device_id, Packet(next(self._ids), "icmp", str(source), str(destination), ttl=ttl,
                                    sport=ident, dport=ident, kind="echo request"))
        return self._got(device_id, lambda p: p.proto == "icmp" and p.sport == ident and p.kind != "echo request")

    def _do_ping(self, device_id, target, lines):
        destination = self._prepare(device_id, target, lines)
        if destination is None:
            return False
        lines.append(f"Pinging {destination}")
        reply = self._echo(device_id, destination, 64)
        if reply is None or reply.kind != "echo reply":
            return False
        lines.append(f"Reply from {reply.src}: TTL={reply.ttl}")
        return True

    def _do_traceroute(self, device_id, target, lines):
        destination = self._prepare(device_id, target, lines)
        if destination is None:
            return False
        lines.append(f"Tracing route to {destination}")
        for ttl in range(1, 31):
            reply = self._echo(device_id, destination, ttl)
            if reply is None:
                lines.append(f"{ttl:>3}  *")
                return False
            lines.append(f"{ttl:>3}  {reply.src}")
            if reply.kind == "echo reply":
                return True
        return False

    def _do_dns(self, device_id, target, lines):
        self.ensure_lease(device_id)
        address = self._dns(device_id, target.lower())
        if address:
            lines.append(f"{target} has address {address}")
        return address is not None

    def _do_http(self, device_id, target, lines):
        destination = self._prepare(device_id, target.removeprefix("http://").strip("/"), lines)
        source = destination and self._source_for(device_id, destination)
        if source is None:
            return False
        sport = 49152 + next(self._ident)

        def exchange(kind, **data):
            before = len(self.inbox)
            self.send(device_id, Packet(next(self._ids), "tcp", str(source), str(destination),
                                        sport=sport, dport=80, kind=kind, data=data))
            return next((p for d, p in self.inbox[before:]
                         if d == device_id and p.proto == "tcp" and p.dport == sport), None)

        answer = exchange("", flags="SYN")
        if answer is None:
            return False
        if answer.data.get("flags") == "RST":
            self.fail(device_id, 4, "Connection refused: nothing listens on TCP port 80.",
                      "Enable the HTTP server on the target.")
            return False
        exchange("", flags="ACK")
        response = exchange("GET /", app="HTTP")
        if response is None:
            return False
        lines.append(f"HTTP/1.1 {response.kind} from {destination}")
        return True

    def _do_dhcp(self, device_id, target, lines):
        device = self.t.devices[device_id]
        names = [n for n in interface_names(device.kind, device.config)
                 if l2.iface_of(device, n).dhcp and self.iface_up(device, n)]
        if not names:
            self.failure = Failure(device.name, 3, "No working interface is set to use DHCP.",
                                   "Tick 'Get address by DHCP' on a connected interface.")
            return False
        for name in names:
            self.tables.get((device_id, "lease"), {}).pop(name, None)
            self._cache.clear()
            self._dhcp(device_id, name)
            lease = self.tables.get((device_id, "lease"), {}).get(name)
            if not lease:
                return False
            lines.append(f"{name}: {lease[0]} gateway {lease[1] or '-'} dns {lease[2] or '-'}")
        return True


def tables_at(result: Result, index: int) -> dict:
    """Tables as they were after event number index (-1 means before the run)."""
    tables = _copy(result.initial)
    for event in result.events[: index + 1]:
        for device, table, key, row in event.deltas:
            tables.setdefault((device, table), {})[key] = row
    return tables

