"""Address, MAC and VLAN parsing with explanations a learner can act on."""
import hashlib
import ipaddress
import re
from functools import lru_cache


def parse_ip(text: str):
    try:
        return ipaddress.ip_address(text.strip())
    except ValueError:
        raise ValueError(f"'{text}' is not an IP address. IPv4 is four numbers from 0 to 255 "
                         "separated by dots.") from None


def parse_interface(text: str, version: int):
    if "/" not in text:
        raise ValueError("Add the prefix length, for example 192.168.1.10/24.")
    address, _, prefix = text.strip().partition("/")
    ip = parse_ip(address)
    if ip.version != version:
        raise ValueError(f"This field takes an IPv{version} address.")
    top = 32 if version == 4 else 128
    if not prefix.isdecimal() or int(prefix) > top:
        raise ValueError(f"The prefix length must be a number from 0 to {top}.")
    if ip.is_multicast or ip.is_unspecified or ip.is_loopback:
        raise ValueError("Multicast, loopback and all-zero addresses cannot be assigned to an interface.")
    return ipaddress.ip_interface(f"{ip}/{prefix}")


def parse_network(text: str):
    text = text.strip()
    if text == "default":
        return ipaddress.ip_network("0.0.0.0/0")
    if "/" not in text:
        raise ValueError(f"'{text}' needs a prefix length, for example 10.0.0.0/24.")
    try:
        return ipaddress.ip_network(text, strict=True)
    except ValueError:
        raise ValueError(f"'{text}' is not a network address. Host bits must be zero.") from None


def host_warning(interface) -> str:
    net = interface.network
    if net.version == 4 and net.prefixlen < 31:
        if interface.ip == net.network_address:
            return "This is the network address itself; hosts cannot use it."
        if interface.ip == net.broadcast_address:
            return "This is the broadcast address of the subnet; hosts cannot use it."
    return ""


def parse_mac(text: str) -> str:
    digits = re.sub(r"[:.\-]", "", text.strip()).lower()
    if not re.fullmatch(r"[0-9a-f]{12}", digits):
        raise ValueError("A MAC address has 12 hexadecimal digits.")
    if int(digits[:2], 16) & 1:
        raise ValueError("An interface needs a unicast MAC; the first byte must be even.")
    return ":".join(digits[i:i + 2] for i in range(0, 12, 2))


def auto_mac(device_id: str, name: str) -> str:
    digest = hashlib.sha256(f"{device_id}/{name}".encode()).digest()
    return "02:" + ":".join(f"{b:02x}" for b in digest[:5])


def vlan_id(text) -> int:
    try:
        value = int(str(text).strip())
    except ValueError:
        value = 0
    if not 1 <= value <= 4094:
        raise ValueError("A VLAN ID is a number from 1 to 4094.")
    return value


@lru_cache(maxsize=512)
def vlan_set(text: str) -> frozenset[int]:
    result: set[int] = set()
    for part in filter(None, (p.strip() for p in text.split(","))):
        low, dash, high = part.partition("-")
        first, last = vlan_id(low), vlan_id(high if dash else low)
        if last < first:
            raise ValueError(f"The VLAN range {part} is backwards.")
        result.update(range(first, last + 1))
    return frozenset(result)
