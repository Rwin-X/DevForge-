"""Network section. No packets are sent and no remote service is contacted."""

from __future__ import annotations

import platform
import socket
import struct

import psutil

from ..formatting import fmt_bytes_exact
from ..report import Section
from ..util import IS_LINUX, IS_MAC, IS_WINDOWS, as_list, powershell_json, read_text, run_command

_DUPLEX = {
    getattr(psutil, "NIC_DUPLEX_FULL", 2): "Full",
    getattr(psutil, "NIC_DUPLEX_HALF", 1): "Half",
    getattr(psutil, "NIC_DUPLEX_UNKNOWN", 0): None,
}


def parse_proc_route(text: str | None) -> list[tuple[str, str]]:
    """Return (interface, gateway) pairs of default IPv4 routes from /proc/net/route."""
    routes = []
    for line in (text or "").splitlines()[1:]:
        fields = line.split()
        if len(fields) < 4 or fields[1] != "00000000":
            continue
        try:
            flags = int(fields[3], 16)
            gateway = socket.inet_ntoa(struct.pack("<L", int(fields[2], 16)))
        except (ValueError, struct.error):
            continue
        if flags & 0x2:  # RTF_GATEWAY
            routes.append((fields[0], gateway))
    return routes


def parse_resolv_conf(text: str | None) -> list[str]:
    servers = []
    for line in (text or "").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] == "nameserver" and parts[1] not in servers:
            servers.append(parts[1])
    return servers


def parse_scutil_dns(text: str | None) -> list[str]:
    servers = []
    for line in (text or "").splitlines():
        if "nameserver[" in line and ":" in line:
            address = line.split(":", 1)[1].strip()
            if address and address not in servers:
                servers.append(address)
    return servers


def _routing() -> tuple[list[str], list[str]]:
    gateways: list[str] = []
    dns: list[str] = []
    if IS_LINUX:
        gateways = [f"{gw} via {iface}" for iface, gw in parse_proc_route(read_text("/proc/net/route"))]
        dns = parse_resolv_conf(read_text("/etc/resolv.conf"))
    elif IS_WINDOWS:
        routes = powershell_json("Get-NetRoute -DestinationPrefix '0.0.0.0/0' | Select-Object NextHop,InterfaceAlias,RouteMetric")
        gateways = [f"{r.get('NextHop')} via {r.get('InterfaceAlias')}" for r in as_list(routes) if isinstance(r, dict)]
        servers = powershell_json("Get-DnsClientServerAddress -AddressFamily IPv4 | Select-Object -ExpandProperty ServerAddresses")
        dns = [s for s in dict.fromkeys(as_list(servers)) if isinstance(s, str)]
    elif IS_MAC:
        info = run_command(["route", "-n", "get", "default"]) or ""
        gw = iface = None
        for line in info.splitlines():
            line = line.strip()
            if line.startswith("gateway:"):
                gw = line.split(":", 1)[1].strip()
            elif line.startswith("interface:"):
                iface = line.split(":", 1)[1].strip()
        if gw:
            gateways = [f"{gw} via {iface}" if iface else gw]
        dns = parse_scutil_dns(run_command(["scutil", "--dns"]))
    return gateways, dns


def collect(context: dict | None = None) -> Section:
    section = Section("network", "Network")
    general = section.group("General")
    general.add("Host name", platform.node())
    gateways, dns = _routing()
    for gateway in gateways:
        general.add("Default gateway", gateway)
    if not gateways:
        general.add("Default gateway", "None")
    for server in dns:
        general.add("DNS server", server)
    section.note("Only local configuration is read. No packets are sent and no external service is queried, so the public IP address is not shown.")

    addrs = psutil.net_if_addrs()
    stats = psutil.net_if_stats()
    try:
        counters = psutil.net_io_counters(pernic=True)
    except OSError:
        counters = {}
    for name in sorted(addrs):
        group = section.group(f"Interface {name}")
        st = stats.get(name)
        if st:
            group.add("State", "Up" if st.isup else "Down")
            group.add("Link speed", f"{st.speed} Mbit/s" if st.speed else None)
            group.add("Duplex", _DUPLEX.get(st.duplex))
            group.add("MTU", st.mtu)
        for a in addrs[name]:
            if a.family == socket.AF_INET:
                group.add("IPv4 address", a.address)
                group.add("IPv4 netmask", a.netmask)
                group.add("IPv4 broadcast", a.broadcast)
            elif a.family == socket.AF_INET6:
                group.add("IPv6 address", a.address)
                group.add("IPv6 netmask", a.netmask)
            elif a.family == psutil.AF_LINK:
                group.add("Hardware (MAC) address", a.address)
        c = counters.get(name)
        if c:
            group.add("Bytes received", fmt_bytes_exact(c.bytes_recv))
            group.add("Bytes sent", fmt_bytes_exact(c.bytes_sent))
            group.add("Packets received", f"{c.packets_recv:,}")
            group.add("Packets sent", f"{c.packets_sent:,}")
            group.add("Receive errors / drops", f"{c.errin:,} / {c.dropin:,}")
            group.add("Send errors / drops", f"{c.errout:,} / {c.dropout:,}")
    return section.prune()
