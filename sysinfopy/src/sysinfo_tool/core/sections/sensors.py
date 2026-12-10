"""Temperature and fan sensors section."""

from __future__ import annotations

import glob
import os

import psutil

from ..formatting import fmt_temp
from ..report import Section
from ..util import IS_LINUX, IS_MAC, IS_WINDOWS, as_list, powershell_json, read_number, read_text


def collect(context: dict | None = None) -> Section:
    section = Section("sensors", "Sensors")
    found = False
    temps = psutil.sensors_temperatures() if hasattr(psutil, "sensors_temperatures") else {}
    for chip, entries in sorted(temps.items()):
        group = section.group(f"Temperature chip {chip}")
        for i, e in enumerate(entries):
            label = e.label or f"Sensor {i + 1}"
            text = fmt_temp(e.current)
            limits = []
            if e.high is not None:
                limits.append(f"high {e.high:.1f}")
            if e.critical is not None:
                limits.append(f"critical {e.critical:.1f}")
            group.add(label, text + (f"  ({', '.join(limits)})" if limits else ""))
            found = True

    if IS_LINUX and not temps:
        group = section.group("Thermal zones")
        for zone in sorted(glob.glob("/sys/class/thermal/thermal_zone*")):
            value = read_number(os.path.join(zone, "temp"))
            if value is not None:
                group.add(read_text(os.path.join(zone, "type")) or os.path.basename(zone), fmt_temp(value / 1000.0))
                found = True

    if IS_WINDOWS and not found:
        zones = [z for z in as_list(powershell_json(
            "Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature | "
            "Select-Object InstanceName,CurrentTemperature")) if isinstance(z, dict)]
        group = section.group("ACPI thermal zones")
        for z in zones:
            raw = z.get("CurrentTemperature")
            if isinstance(raw, (int, float)):
                group.add(str(z.get("InstanceName")), fmt_temp(raw / 10.0 - 273.15))
                found = True
        if not zones:
            section.note("ACPI thermal zones are not exposed or require administrator rights on Windows.")

    fans = psutil.sensors_fans() if hasattr(psutil, "sensors_fans") else {}
    for chip, entries in sorted(fans.items()):
        group = section.group(f"Fan chip {chip}")
        for i, e in enumerate(entries):
            group.add(e.label or f"Fan {i + 1}", f"{e.current} RPM")
            found = True

    if not found:
        group = section.group("Status")
        group.add("Sensors", "No temperature or fan sensors are exposed to user space on this system")
        if IS_MAC:
            section.note("macOS does not expose temperature or fan sensors without privileged tools.")
        if IS_LINUX:
            section.note("Virtual machines and some laptops do not publish hwmon or thermal data.")
    return section.prune()
