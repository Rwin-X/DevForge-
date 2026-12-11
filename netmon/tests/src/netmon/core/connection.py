"""Plain data model for one network connection. No Qt, no I/O."""

from __future__ import annotations

from dataclasses import dataclass

# psutil status strings we treat as "listening" / "established" for stat tiles.
LISTEN_STATUSES = {"LISTEN"}
ESTABLISHED_STATUSES = {"ESTABLISHED"}


@dataclass(frozen=True)
class Connection:
    """One row of connection data, already flattened to display-ready strings."""

    key: str  # stable identity for diffing between polls
    protocol: str  # "TCP" | "UDP"
    local_addr: str
    local_port: int
    remote_addr: str
    remote_port: int
    status: str
    pid: int | None
    process_name: str
    family: str  # "IPv4" | "IPv6"

    @property
    def local(self) -> str:
        return f"{self.local_addr}:{self.local_port}" if self.local_port else self.local_addr

    @property
    def remote(self) -> str:
        if self.remote_port:
            return f"{self.remote_addr}:{self.remote_port}"
        return "-"

    @property
    def pid_display(self) -> str:
        return str(self.pid) if self.pid else "-"
