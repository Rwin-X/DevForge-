"""Section registry and report assembly. No Qt."""

from __future__ import annotations

from collections.abc import Callable

from .report import Report, Section
from .sections import battery, cpu, graphics, memory, network, sensors, storage, system

SECTIONS: list[tuple[str, str, Callable[[dict | None], Section]]] = [
    ("system", "System", system.collect),
    ("cpu", "CPU", cpu.collect),
    ("memory", "Memory", memory.collect),
    ("storage", "Storage", storage.collect),
    ("graphics", "Graphics & Displays", graphics.collect),
    ("network", "Network", network.collect),
    ("battery", "Battery & Power", battery.collect),
    ("sensors", "Sensors", sensors.collect),
]


def section_keys() -> list[str]:
    return [key for key, _, _ in SECTIONS]


def collect_section(key: str, context: dict | None = None) -> Section:
    """Collect one section. A failing collector yields a section carrying the error."""
    for sec_key, title, func in SECTIONS:
        if sec_key == key:
            try:
                return func(context)
            except Exception as exc:  # noqa: BLE001 - one broken source must not break the report
                failed = Section(key, title)
                failed.error = f"{type(exc).__name__}: {exc}"
                return failed
    raise KeyError(key)


def collect_all(context: dict | None = None) -> Report:
    return Report([collect_section(key, context) for key in section_keys()])
