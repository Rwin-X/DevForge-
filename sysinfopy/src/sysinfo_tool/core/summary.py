"""Short overview lines derived from collected sections. No Qt."""

from __future__ import annotations

from .report import Section


def find_value(sections: dict[str, Section], key: str, label: str, group_prefix: str | None = None) -> str | None:
    """Return the first row value with the given label in a section (optionally in a matching group)."""
    section = sections.get(key)
    if section is None:
        return None
    for group in section.groups:
        if group_prefix and not group.title.startswith(group_prefix):
            continue
        for row in group.rows:
            if row.label == label:
                return row.value
    return None


def build_summary(sections: dict[str, Section]) -> list[tuple[str, str]]:
    """Pick the headline facts for the overview page from whatever has been collected so far."""
    lines: list[tuple[str, str]] = []

    def add(label: str, value: str | None) -> None:
        if value:
            lines.append((label, value))

    add("Host", find_value(sections, "system", "Host name"))
    os_name = (
        find_value(sections, "system", "Distribution")
        or find_value(sections, "system", "Edition")
        or find_value(sections, "system", "Product")
    )
    release = find_value(sections, "system", "Release")
    add("Operating system", f"{os_name} (kernel/build {release})" if os_name and release else os_name or release)
    maker = find_value(sections, "system", "System vendor") or find_value(sections, "system", "System manufacturer")
    product = find_value(sections, "system", "Product name") or find_value(sections, "system", "System model") \
        or find_value(sections, "system", "Model name")
    add("Machine", " ".join(x for x in (maker, product) if x))
    cpu = find_value(sections, "cpu", "Model")
    physical = find_value(sections, "cpu", "Physical cores")
    logical = find_value(sections, "cpu", "Logical processors")
    if cpu:
        counts = f" ({physical} cores, {logical} threads)" if physical and logical else ""
        add("Processor", cpu + counts)
    add("Memory", find_value(sections, "memory", "Total", "Physical memory"))
    add("Graphics", find_value(sections, "graphics", "Name"))
    add("Uptime", find_value(sections, "system", "Uptime"))
    state = find_value(sections, "battery", "State", "Battery")
    level = find_value(sections, "battery", "Charge level (OS)") or find_value(sections, "battery", "Charge level", "Battery")
    health = find_value(sections, "battery", "Health (full / design)")
    if state or level:
        add("Battery", ", ".join(x for x in (level, state, f"health {health}" if health else None) if x))
    return lines
