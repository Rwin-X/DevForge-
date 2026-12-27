"""Subnet calculator, VLSM planner and number base converter."""
import ipaddress
import math


def subnet_info(text: str) -> list[tuple[str, str]]:
    try:
        interface = ipaddress.ip_interface(text.strip())
    except ValueError:
        raise ValueError("Enter an address with a prefix, such as 192.168.1.10/26.") from None
    net = interface.network
    rows = [("Network", str(net)), ("Netmask", str(net.netmask))]
    if net.version == 6:
        return rows + [("First address", str(net[0])), ("Last address", str(net[-1])),
                       ("Addresses", f"2^{128 - net.prefixlen}")]
    usable = net.num_addresses - 2 if net.prefixlen < 31 else net.num_addresses
    first, last = (net[1], net[-2]) if net.prefixlen < 31 else (net[0], net[-1])
    return rows + [("Wildcard", str(net.hostmask)), ("Broadcast", str(net.broadcast_address)),
                   ("First host", str(first)), ("Last host", str(last)), ("Usable hosts", str(usable)),
                   ("Private", "yes" if net.is_private else "no"),
                   ("Address in binary", ".".join(f"{b:08b}" for b in interface.ip.packed))]


def vlsm(base: str, needs: list[tuple[str, int]]) -> list[tuple]:
    """Largest first. Returns (name, hosts needed, subnet, first host, last host, broadcast)."""
    try:
        network = ipaddress.IPv4Network(base.strip())
    except ValueError:
        raise ValueError("Enter a base network such as 192.168.1.0/24.") from None
    cursor, out = int(network.network_address), []
    for name, hosts in sorted(needs, key=lambda n: -n[1]):
        if hosts < 1 or hosts > 2 ** 24:
            raise ValueError(f"{name}: the host count must be between 1 and {2 ** 24}.")
        bits = max(2, math.ceil(math.log2(hosts + 2)))
        size = 2 ** bits
        if cursor + size - 1 > int(network.broadcast_address):
            raise ValueError(f"{name} does not fit: {network} is too small for this plan.")
        subnet = ipaddress.IPv4Network((cursor, 32 - bits))
        out.append((name, hosts, str(subnet), str(subnet[1]), str(subnet[-2]), str(subnet[-1])))
        cursor += size
    return out


def parse_needs(text: str) -> list[tuple[str, int]]:
    needs = []
    for line in filter(str.strip, text.splitlines()):
        words = line.split()
        if len(words) != 2 or not words[1].isdecimal():
            raise ValueError("Write one subnet per line as: name hosts")
        needs.append((words[0], int(words[1])))
    if not needs:
        raise ValueError("Add at least one line, for example: sales 50")
    return needs


def convert(text: str, base: str) -> list[tuple[str, str]]:
    """base is Decimal, Binary or Hexadecimal; dotted values are converted part by part."""
    radix = {"Decimal": 10, "Binary": 2, "Hexadecimal": 16}[base]
    try:
        parts = [int(p, radix) for p in text.strip().split(".")]
        if any(p < 0 or p >= 2 ** 64 or (len(parts) > 1 and p > 255) for p in parts):
            raise ValueError
    except ValueError:
        raise ValueError(f"'{text}' is not a valid {base.lower()} value. "
                         "Each part of a dotted address is 0 to 255.") from None
    wide = len(parts) > 1
    return [("Decimal", ".".join(str(p) for p in parts)),
            ("Binary", ".".join(f"{p:08b}" if wide else f"{p:b}" for p in parts)),
            ("Hexadecimal", ".".join(f"{p:02X}" if wide else f"{p:X}" for p in parts))]
