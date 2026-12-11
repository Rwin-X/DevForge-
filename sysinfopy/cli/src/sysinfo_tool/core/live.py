"""Live metric sampling with rate computation. No Qt."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import psutil


def counter_rate(previous: float | None, current: float | None, seconds: float) -> float:
    """Rate of a monotonically increasing counter; resets and wraps yield 0."""
    if previous is None or current is None or seconds <= 0 or current < previous:
        return 0.0
    return (current - previous) / seconds


def _is_loopback(name: str) -> bool:
    lowered = name.lower()
    return lowered == "lo" or lowered.startswith("lo0") or "loopback" in lowered


@dataclass
class Sample:
    timestamp: float
    cpu_percent: float
    cpu_per_core: list[float]
    cpu_freq_mhz: float | None
    mem_percent: float
    mem_used: int
    mem_total: int
    swap_percent: float
    disk_read_bps: float
    disk_write_bps: float
    net_down_bps: float
    net_up_bps: float
    battery_percent: float | None
    battery_plugged: bool | None
    temperature_c: float | None
    extra: dict = field(default_factory=dict)


class LiveSampler:
    """Reads cumulative OS counters and converts them to rates between calls."""

    def __init__(self) -> None:
        psutil.cpu_percent(percpu=True)  # prime the CPU baseline
        self._last_time: float | None = None
        self._last_disk: tuple[int, int] | None = None
        self._last_net: tuple[int, int] | None = None

    def _disk(self) -> tuple[int, int] | None:
        try:
            counters = psutil.disk_io_counters()
        except (OSError, RuntimeError):
            return None
        return None if counters is None else (counters.read_bytes, counters.write_bytes)

    def _net(self) -> tuple[int, int] | None:
        try:
            per_nic = psutil.net_io_counters(pernic=True)
        except OSError:
            return None
        recv = sent = 0
        for name, c in per_nic.items():
            if not _is_loopback(name):
                recv += c.bytes_recv
                sent += c.bytes_sent
        return recv, sent

    @staticmethod
    def _hottest() -> float | None:
        if not hasattr(psutil, "sensors_temperatures"):
            return None
        try:
            readings = [e.current for entries in psutil.sensors_temperatures().values() for e in entries if e.current]
        except OSError:
            return None
        return max(readings) if readings else None

    def sample(self) -> Sample:
        now = time.monotonic()
        seconds = 0.0 if self._last_time is None else now - self._last_time
        per_core = psutil.cpu_percent(percpu=True)
        total = sum(per_core) / len(per_core) if per_core else 0.0
        freq = psutil.cpu_freq()
        vm, sm = psutil.virtual_memory(), psutil.swap_memory()
        disk, net = self._disk(), self._net()
        read_bps = write_bps = down_bps = up_bps = 0.0
        if disk and self._last_disk:
            read_bps = counter_rate(self._last_disk[0], disk[0], seconds)
            write_bps = counter_rate(self._last_disk[1], disk[1], seconds)
        if net and self._last_net:
            down_bps = counter_rate(self._last_net[0], net[0], seconds)
            up_bps = counter_rate(self._last_net[1], net[1], seconds)
        self._last_time, self._last_disk, self._last_net = now, disk, net
        battery = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
        return Sample(
            timestamp=time.time(),
            cpu_percent=total,
            cpu_per_core=per_core,
            cpu_freq_mhz=freq.current if freq else None,
            mem_percent=vm.percent,
            mem_used=vm.used,
            mem_total=vm.total,
            swap_percent=sm.percent,
            disk_read_bps=read_bps,
            disk_write_bps=write_bps,
            net_down_bps=down_bps,
            net_up_bps=up_bps,
            battery_percent=battery.percent if battery else None,
            battery_plugged=battery.power_plugged if battery else None,
            temperature_c=self._hottest(),
        )
