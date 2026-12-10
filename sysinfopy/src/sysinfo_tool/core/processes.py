"""Process and connection listing. No Qt."""

from __future__ import annotations

import socket

import psutil

from .formatting import fmt_timestamp

PROCESS_ATTRS = ["pid", "name", "username", "cpu_percent", "memory_info", "memory_percent", "num_threads", "status", "create_time", "exe"]


def snapshot_processes() -> list[dict]:
    """List processes. CPU percent is relative to the whole machine and is 0 on the first call."""
    cores = psutil.cpu_count(logical=True) or 1
    rows = []
    for proc in psutil.process_iter(PROCESS_ATTRS, ad_value=None):
        info = proc.info
        mem = info.get("memory_info")
        rows.append({
            "pid": info.get("pid"),
            "name": info.get("name") or "",
            "user": info.get("username") or "",
            "cpu": (info.get("cpu_percent") or 0.0) / cores,
            "rss": mem.rss if mem else 0,
            "mem_percent": info.get("memory_percent") or 0.0,
            "threads": info.get("num_threads") or 0,
            "status": info.get("status") or "",
            "started": fmt_timestamp(info.get("create_time")),
            "exe": info.get("exe") or "",
        })
    return rows


def _endpoint(addr) -> str:
    if not addr:
        return ""
    return f"{addr.ip}:{addr.port}"


def snapshot_connections() -> tuple[list[dict], str | None]:
    """Return (rows, warning). The warning is set when the OS restricts the listing."""
    warning = None
    try:
        connections = psutil.net_connections(kind="inet")
    except (psutil.AccessDenied, PermissionError):
        return [], "Listing network connections requires administrator or root privileges on this system."
    names: dict[int, str] = {}
    rows = []
    for c in connections:
        name = ""
        if c.pid:
            if c.pid not in names:
                try:
                    names[c.pid] = psutil.Process(c.pid).name()
                except (psutil.Error, OSError):
                    names[c.pid] = ""
            name = names[c.pid]
        rows.append({
            "proto": "TCP" if c.type == socket.SOCK_STREAM else "UDP",
            "family": "IPv6" if c.family == socket.AF_INET6 else "IPv4",
            "local": _endpoint(c.laddr),
            "remote": _endpoint(c.raddr),
            "status": c.status if c.status != "NONE" else "",
            "pid": c.pid or 0,
            "process": name,
        })
    if connections and not any(r["pid"] for r in rows):
        warning = "Process names are hidden without elevated privileges."
    return rows, warning
