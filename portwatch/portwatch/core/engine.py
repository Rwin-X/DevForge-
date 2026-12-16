"""Network connection snapshots, risk flags and export. No Qt imports."""
from __future__ import annotations

import csv
import io
import json
import socket
from dataclasses import asdict, dataclass

import psutil

# Services that should rarely be reachable from other machines.
RISKY_PORTS = {
    21: "FTP", 23: "Telnet", 135: "RPC", 139: "NetBIOS", 445: "SMB",
    1433: "MSSQL", 3306: "MySQL", 3389: "RDP", 5432: "PostgreSQL",
    5900: "VNC", 6379: "Redis", 9200: "Elasticsearch", 27017: "MongoDB",
}
WILDCARD = {"0.0.0.0", "::", ""}


@dataclass(frozen=True)
class Conn:
    proto: str
    laddr: str
    lport: int
    raddr: str
    rport: int
    status: str
    pid: int
    process: str

    @property
    def key(self) -> tuple:
        return (self.proto, self.laddr, self.lport, self.raddr, self.rport, self.pid)

    @property
    def exposed(self) -> bool:
        """Bound to all interfaces, so reachable from other hosts."""
        listening = self.status == "LISTEN" or (self.proto == "udp" and not self.raddr)
        return listening and self.laddr in WILDCARD

    @property
    def risk(self) -> str:
        if self.exposed and self.lport in RISKY_PORTS:
            return f"exposed {RISKY_PORTS[self.lport]}"
        return ""


def snapshot() -> list[Conn]:
    """Current TCP/UDP sockets. May raise psutil.AccessDenied (macOS without root)."""
    names: dict[int, str] = {}
    out: list[Conn] = []
    for c in psutil.net_connections(kind="inet"):
        pid = c.pid or 0
        if pid and pid not in names:
            try:
                names[pid] = psutil.Process(pid).name()
            except (psutil.Error, OSError):
                names[pid] = "?"
        out.append(
            Conn(
                proto="tcp" if c.type == socket.SOCK_STREAM else "udp",
                laddr=c.laddr.ip if c.laddr else "",
                lport=c.laddr.port if c.laddr else 0,
                raddr=c.raddr.ip if c.raddr else "",
                rport=c.raddr.port if c.raddr else 0,
                status="" if c.status == psutil.CONN_NONE else c.status,
                pid=pid,
                process=names.get(pid, ""),
            )
        )
    out.sort(key=lambda c: (c.status != "LISTEN", c.lport, c.raddr))
    return out


def new_keys(previous: set | None, conns: list[Conn]) -> set:
    """Keys present now but not in the previous snapshot."""
    if previous is None:
        return set()
    return {c.key for c in conns} - previous


def summarize(conns: list[Conn]) -> dict[str, int]:
    return {
        "total": len(conns),
        "listening": sum(c.status == "LISTEN" for c in conns),
        "exposed": sum(c.exposed for c in conns),
        "flagged": sum(bool(c.risk) for c in conns),
    }


def _rows(conns: list[Conn]) -> list[dict]:
    return [{**asdict(c), "exposed": c.exposed, "risk": c.risk} for c in conns]


def to_json(conns: list[Conn]) -> str:
    return json.dumps(_rows(conns), indent=1)


def to_csv(conns: list[Conn]) -> str:
    buf = io.StringIO()
    fields = [*Conn.__dataclass_fields__, "exposed", "risk"]
    writer = csv.DictWriter(buf, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(_rows(conns))
    return buf.getvalue()
