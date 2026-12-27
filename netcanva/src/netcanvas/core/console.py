"""Small command line for a device."""
from . import l2
from .engine import Sim, Result
from .fields import ROUTING, SWITCHES, interface_names, rule_text

HELP = """ping TARGET          tracert TARGET       nslookup NAME
curl URL             ipconfig [/all]      ipconfig /renew
arp -a               show ip route        show mac address-table
show vlan            show spanning-tree   show ip nat translations
show access-lists    show ip dhcp binding help"""

_RUN = {"ping": "ping", "tracert": "traceroute", "traceroute": "traceroute", "nslookup": "dns", "curl": "http"}


def execute(sim: Sim, device_id: str, command: str) -> tuple[str, Result | None]:
    device = sim.t.devices[device_id]
    words = command.split()
    if not words:
        return "", None
    text = " ".join(words).lower()
    if words[0].lower() in _RUN and len(words) == 2:
        result = sim.run(_RUN[words[0].lower()], device_id, words[1])
        return "\n".join(result.lines), result
    if text == "ipconfig /renew":
        result = sim.run("dhcp", device_id)
        return "\n".join(result.lines), result
    rows = sim.tables.get
    if text == "help":
        return HELP, None
    if text in ("ipconfig", "ipconfig /all"):
        out = []
        for name in interface_names(device.kind, device.config):
            if name not in device.config.interfaces and device.kind in SWITCHES | {"router", "firewall"}:
                continue
            ips = [i.with_prefixlen for n, i in sim.addresses(device_id) if n == name]
            out.append(f"{name}: {'up' if sim.iface_up(device, name) else 'down'}  {' '.join(ips) or 'no address'}")
            if text.endswith("/all"):
                out.append(f"   MAC {l2.mac_of(device, name)}")
        out.append(f"Gateway: {device.config.gateway or '-'}   DNS: {device.config.dns or '-'}")
        return "\n".join(out), None
    if text == "arp -a":
        out = [f"{ip:<20} {mac}  {name}" for ip, (mac, name) in rows((device_id, "arp"), {}).items()]
    elif text == "show ip route" and (device.kind in ROUTING or device.config.interfaces):
        out = [f"{e.source[0].upper()}  {str(e.network):<20} {'via ' + str(e.via) if e.via else 'directly'}  {e.iface}"
               for e in sim.routes(device_id)]
    elif text == "show mac address-table":
        out = [f"VLAN {vlan:<5} {mac}  {port}" for (vlan, mac), port in rows((device_id, "mac"), {}).items()]
    elif text == "show vlan" and device.kind in SWITCHES:
        ports: dict = {}
        for name in interface_names(device.kind, device.config):
            iface = l2.iface_of(device, name)
            if not name.startswith("Vlan") and iface.mode == "access":
                ports.setdefault(iface.vlan, []).append(name)
        out = [f"VLAN {v:<5} {', '.join(p)}" for v, p in sorted(ports.items())]
        out += [f"Trunk {n}: native {i.native}, allowed {i.allowed}"
                for n, i in device.config.interfaces.items() if i.mode == "trunk"]
    elif text == "show spanning-tree" and device.kind in SWITCHES:
        blocked, roots = l2.spanning_tree(sim.t)
        root = roots.get(device_id)
        out = ["Spanning tree is disabled." if root is None else f"Root bridge: {sim.name(root)}",
               f"Priority: {device.config.priority}"]
        out += [f"{port}: blocking" for d, port in sorted(blocked) if d == device_id]
    elif text == "show ip nat translations":
        out = [f"{proto} {inside}:{iport} -> {public}:{port}"
               for (proto, port), (inside, iport, public) in rows((device_id, "nat"), {}).items()]
        out += [f"static {a} -> {b}" for a, b in device.config.static_nat.items()]
    elif text == "show access-lists":
        out = [line for n, rules in device.config.acls.items()
               for line in [f"{n}:", *(f"  {i} {rule_text(r)}" for i, r in enumerate(rules, 1))]]
    elif text == "show ip dhcp binding":
        out = [f"{ip:<16} {mac}  {host}" for ip, (mac, host) in rows((device_id, "dhcp"), {}).items()]
    else:
        return f"Unknown or unsupported command on this device: {command}. Type help.", None
    return "\n".join(out) or "(empty)", None
