"""Fetch and summarize live network connections. No Qt.

Depends on psutil only. Every function here takes plain arguments and
returns plain values, so it is testable without a display and runnable
from a plain CLI.
"""

from __future__ import annotations

import socket
from dataclasses import dataclass

import psutil

from .connection import Connection, ESTABLISHED_STATUSES, LISTEN_STATUSES

_PROTO_MAP = {
    (socket.SOCK_STREAM, socket.AF_INET): "TCP",
    (socket.SOCK_STREAM, socket.AF_INET6): "TCP",
    (socket.SOCK_DGRAM, socket.AF_INET): "UDP",
    (socket.SOCK_DGRAM, socket.AF_INET6): "UDP",
}


def _family_name(family: socket.AddressFamily) -> str:
    return "IPv6" if family == socket.AF_INET6 else "IPv4"


def _process_name(pid: int | None, cache: dict[int, str]) -> str:
    if pid is None:
        return "-"
    if pid in cache:
        return cache[pid]
    try:
        name = psutil.Process(pid).name()
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        name = "-"
    cache[pid] = name
    return name


def fetch_connections() -> list[Connection]:
    """Return every current TCP/UDP connection as a flat, display-ready list.

    Resolving a PID to a process name can fail per-connection (permissions,
    the process having exited between syscalls); such rows still get a
    "-" name rather than being dropped, so the count the UI shows matches
    what the OS reported.
    """
    name_cache: dict[int, str] = {}
    rows: list[Connection] = []
    for c in psutil.net_connections(kind="inet"):
        protocol = _PROTO_MAP.get((c.type, c.family), "?")
        laddr = c.laddr
        raddr = c.raddr
        local_addr = laddr.ip if laddr else ""
        local_port = laddr.port if laddr else 0
        remote_addr = raddr.ip if raddr else ""
        remote_port = raddr.port if raddr else 0
        status = c.status if protocol == "TCP" else "-"
        key = f"{protocol}:{local_addr}:{local_port}:{remote_addr}:{remote_port}:{c.pid}"
        rows.append(
            Connection(
                key=key,
                protocol=protocol,
                local_addr=local_addr,
                local_port=local_port,
                remote_addr=remote_addr,
                remote_port=remote_port,
                status=status,
                pid=c.pid,
                process_name=_process_name(c.pid, name_cache),
                family=_family_name(c.family),
            )
        )
    return rows


@dataclass(frozen=True)
class Summary:
    total: int
    tcp: int
    udp: int
    listening: int
    established: int
    unresolved_pids: int  # connections with no PID we could attribute


def summarize(rows: list[Connection]) -> Summary:
    tcp = sum(1 for r in rows if r.protocol == "TCP")
    udp = sum(1 for r in rows if r.protocol == "UDP")
    listening = sum(1 for r in rows if r.status in LISTEN_STATUSES)
    established = sum(1 for r in rows if r.status in ESTABLISHED_STATUSES)
    unresolved = sum(1 for r in rows if r.pid is None)
    return Summary(
        total=len(rows),
        tcp=tcp,
        udp=udp,
        listening=listening,
        established=established,
        unresolved_pids=unresolved,
    )


def matches_query(row: Connection, query: str) -> bool:
    """Case-insensitive substring match across the fields a user would search by."""
    if not query:
        return True
    q = query.lower()
    haystack = " ".join(
        (
            row.protocol,
            row.local,
            row.remote,
            row.status,
            row.pid_display,
            row.process_name,
        )
    ).lower()
    return q in haystack
