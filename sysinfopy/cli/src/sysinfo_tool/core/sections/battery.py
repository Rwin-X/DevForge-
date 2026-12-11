"""Battery and power section."""

from __future__ import annotations

import psutil

from ..battery_model import (
    WINDOWS_BATTERY_SCRIPT, AdapterRaw, BatteryRaw, derive, parse_macos_battery,
    parse_windows_batteries, read_linux_power_supplies,
)
from ..formatting import fmt_bool, fmt_duration, fmt_percent, fmt_temp, fmt_unit
from ..report import Section
from ..util import IS_LINUX, IS_MAC, IS_WINDOWS, powershell_json, run_command


def build_section(
    batteries: list[BatteryRaw],
    adapters: list[AdapterRaw],
    os_percent: float | None,
    os_plugged: bool | None,
    os_secsleft: int | None,
) -> Section:
    """Pure function: turn readings into a report section."""
    section = Section("battery", "Battery & Power")
    overview = section.group("Overview")
    if not batteries and os_percent is None:
        overview.add("Battery", "No battery detected (desktop computer, or the battery is not exposed by the OS)")
    else:
        overview.add("Charge level (OS)", fmt_percent(os_percent) if os_percent is not None else None)
        if os_plugged is not None:
            overview.add("Power source", "AC power" if os_plugged else "Battery")
        if os_secsleft == psutil.POWER_TIME_UNLIMITED:
            overview.add("Time remaining (OS)", "Unlimited (on AC power)")
        elif os_secsleft is not None and os_secsleft >= 0:
            overview.add("Time remaining (OS)", fmt_duration(os_secsleft))
        elif os_secsleft == psutil.POWER_TIME_UNKNOWN:
            overview.add("Time remaining (OS)", "Unknown")

    for raw in batteries:
        m = derive(raw)
        group = section.group(f"Battery {raw.name}")
        group.add("State", raw.status)
        group.add("Charge level", fmt_percent(raw.percent) if raw.percent is not None else None)
        group.add("Capacity level", raw.capacity_level)
        group.add("Manufacturer", raw.manufacturer)
        group.add("Model", raw.model)
        group.add("Serial number", raw.serial)
        group.add("Chemistry", raw.technology)
        group.add("Design capacity", fmt_unit(raw.energy_design_wh, "Wh") if raw.energy_design_wh else None)
        group.add("Full charge capacity", fmt_unit(raw.energy_full_wh, "Wh") if raw.energy_full_wh else None)
        group.add("Current energy", fmt_unit(raw.energy_now_wh, "Wh") if raw.energy_now_wh is not None else None)
        if m.health_percent is not None:
            group.add("Health (full / design)", fmt_percent(m.health_percent, 2))
            group.add("Wear", fmt_percent(m.wear_percent, 2))
        group.add("Reported health", raw.health_reported)
        group.add("Cycle count", raw.cycle_count)
        group.add("Voltage", fmt_unit(raw.voltage_v, "V") if raw.voltage_v else None)
        group.add("Design voltage", fmt_unit(raw.voltage_design_v, "V") if raw.voltage_design_v else None)
        if raw.power_w is not None:
            group.add("Power flow", fmt_unit(raw.power_w, "W"))
        group.add("Temperature", fmt_temp(raw.temperature_c) if raw.temperature_c is not None else None)
        if raw.external_power is not None:
            group.add("External power connected", fmt_bool(raw.external_power))
        group.add("Charge start threshold", f"{raw.charge_start_threshold} %" if raw.charge_start_threshold is not None else None)
        group.add("Charge stop threshold", f"{raw.charge_stop_threshold} %" if raw.charge_stop_threshold is not None else None)
        group.add("Estimated time to empty", fmt_duration(m.time_to_empty_s) if m.time_to_empty_s is not None else None)
        group.add("Estimated time to full", fmt_duration(m.time_to_full_s) if m.time_to_full_s is not None else None)
        group.add("Data source", raw.source)
        if m.health_percent is None:
            section.note(f"{raw.name}: design and full-charge capacity are not both reported, so health cannot be computed.")
        if raw.cycle_count is None:
            section.note(f"{raw.name}: cycle count is not exposed by this system.")

    if adapters:
        group = section.group("Power supplies and adapters")
        for a in adapters:
            state = "Online" if a.online else ("Offline" if a.online is not None else None)
            group.add(f"{a.name} ({a.kind})", state, show_na=True)
    if batteries:
        section.note("Time estimates are computed from the instantaneous power flow and ignore the constant-voltage phase of charging.")
    return section.prune()


def read_batteries() -> tuple[list[BatteryRaw], list[AdapterRaw]]:
    if IS_LINUX:
        return read_linux_power_supplies()
    if IS_WINDOWS:
        return parse_windows_batteries(powershell_json(WINDOWS_BATTERY_SCRIPT)), []
    if IS_MAC:
        return parse_macos_battery(run_command(["ioreg", "-rn", "AppleSmartBattery"])), []
    return [], []


def collect(context: dict | None = None) -> Section:
    batteries, adapters = read_batteries()
    info = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    return build_section(
        batteries,
        adapters,
        info.percent if info else None,
        info.power_plugged if info else None,
        info.secsleft if info else None,
    )
