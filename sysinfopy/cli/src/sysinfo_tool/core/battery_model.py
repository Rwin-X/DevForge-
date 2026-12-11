"""Battery data model, per-platform readers and derived metrics. No Qt."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

from .util import as_list, read_int, read_text, to_signed64

POWER_SUPPLY_ROOT = "/sys/class/power_supply"


@dataclass
class BatteryRaw:
    """Normalised battery readings. Energies in Wh, power in W, voltage in V."""

    name: str = "Battery"
    source: str = ""
    status: str | None = None
    percent: float | None = None
    energy_now_wh: float | None = None
    energy_full_wh: float | None = None
    energy_design_wh: float | None = None
    voltage_v: float | None = None
    voltage_design_v: float | None = None
    power_w: float | None = None  # magnitude of the current energy flow
    cycle_count: int | None = None
    temperature_c: float | None = None
    technology: str | None = None
    manufacturer: str | None = None
    model: str | None = None
    serial: str | None = None
    capacity_level: str | None = None
    health_reported: str | None = None
    charge_start_threshold: int | None = None
    charge_stop_threshold: int | None = None
    external_power: bool | None = None


@dataclass
class AdapterRaw:
    name: str
    kind: str | None
    online: bool | None


@dataclass
class BatteryMetrics:
    health_percent: float | None = None
    wear_percent: float | None = None
    time_to_empty_s: float | None = None
    time_to_full_s: float | None = None


def derive(raw: BatteryRaw) -> BatteryMetrics:
    """Compute health, wear and time estimates from normalised readings."""
    metrics = BatteryMetrics()
    if raw.energy_full_wh and raw.energy_design_wh and raw.energy_design_wh > 0:
        metrics.health_percent = raw.energy_full_wh / raw.energy_design_wh * 100.0
        metrics.wear_percent = max(0.0, 100.0 - metrics.health_percent)
    power = raw.power_w
    status = (raw.status or "").lower()
    if power is not None and power > 0.05 and raw.energy_now_wh is not None:
        if status.startswith("discharg"):
            metrics.time_to_empty_s = raw.energy_now_wh / power * 3600.0
        elif status.startswith("charging") and raw.energy_full_wh:
            remaining = max(0.0, raw.energy_full_wh - raw.energy_now_wh)
            metrics.time_to_full_s = remaining / power * 3600.0
    return metrics


# ---------------------------------------------------------------- Linux

def _micro(path: str) -> float | None:
    value = read_int(path)
    return None if value is None else value / 1_000_000.0


def read_linux_power_supplies(root: str = POWER_SUPPLY_ROOT) -> tuple[list[BatteryRaw], list[AdapterRaw]]:
    batteries: list[BatteryRaw] = []
    adapters: list[AdapterRaw] = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return batteries, adapters
    for name in names:
        base = os.path.join(root, name)
        kind = read_text(os.path.join(base, "type"))
        if kind is None:
            continue
        if kind.lower() == "battery":
            batteries.append(_read_linux_battery(name, base))
        else:
            online = read_int(os.path.join(base, "online"))
            adapters.append(AdapterRaw(name, kind, None if online is None else bool(online)))
    return batteries, adapters


def _read_linux_battery(name: str, base: str) -> BatteryRaw:
    def p(file: str) -> str:
        return os.path.join(base, file)

    raw = BatteryRaw(name=name, source=base)
    scope = read_text(p("scope"))
    if scope and scope.lower() == "device":
        raw.name = f"{name} (peripheral)"
    raw.status = read_text(p("status"))
    capacity = read_int(p("capacity"))
    raw.percent = None if capacity is None else float(capacity)
    raw.capacity_level = read_text(p("capacity_level"))
    raw.technology = read_text(p("technology"))
    raw.manufacturer = read_text(p("manufacturer"))
    raw.model = read_text(p("model_name"))
    raw.serial = read_text(p("serial_number"))
    raw.cycle_count = read_int(p("cycle_count"))
    raw.health_reported = read_text(p("health"))
    raw.charge_start_threshold = read_int(p("charge_control_start_threshold"))
    raw.charge_stop_threshold = read_int(p("charge_control_end_threshold"))
    temp = read_int(p("temp"))
    raw.temperature_c = None if temp is None else temp / 10.0

    raw.voltage_v = _micro(p("voltage_now"))
    raw.voltage_design_v = _micro(p("voltage_min_design")) or _micro(p("voltage_max_design"))
    reference_v = raw.voltage_design_v or raw.voltage_v

    # Prefer native energy values (uWh); otherwise convert charge (uAh) with a fixed reference voltage.
    energy_now = _micro(p("energy_now"))
    energy_full = _micro(p("energy_full"))
    energy_design = _micro(p("energy_full_design"))
    if energy_full is None and energy_design is None and reference_v:
        charge_full = _micro(p("charge_full"))
        charge_design = _micro(p("charge_full_design"))
        charge_now = _micro(p("charge_now"))
        energy_full = None if charge_full is None else charge_full * reference_v
        energy_design = None if charge_design is None else charge_design * reference_v
        now_v = raw.voltage_v or reference_v
        energy_now = None if charge_now is None else charge_now * now_v
    raw.energy_now_wh, raw.energy_full_wh, raw.energy_design_wh = energy_now, energy_full, energy_design

    power = _micro(p("power_now"))
    if power is None:
        current = _micro(p("current_now"))
        if current is not None and raw.voltage_v:
            power = abs(current) * raw.voltage_v
    raw.power_w = None if power is None else abs(power)
    return raw


# ---------------------------------------------------------------- Windows

_WIN_CHEMISTRY = {
    1: "Other", 2: "Unknown", 3: "Lead acid", 4: "Nickel cadmium",
    5: "Nickel metal hydride", 6: "Lithium-ion", 7: "Zinc air", 8: "Lithium polymer",
}
_WIN_STATUS = {
    1: "Discharging", 2: "AC connected", 3: "Fully charged", 4: "Low", 5: "Critical",
    6: "Charging", 7: "Charging (high)", 8: "Charging (low)", 9: "Charging (critical)",
    10: "Unknown", 11: "Partially charged",
}

WINDOWS_BATTERY_SCRIPT = (
    "[pscustomobject]@{"
    "static=@(Get-CimInstance -Namespace root/wmi -ClassName BatteryStaticData | "
    "Select-Object DeviceName,DesignedCapacity,ManufactureName,SerialNumber);"
    "full=@(Get-CimInstance -Namespace root/wmi -ClassName BatteryFullChargedCapacity | Select-Object FullChargedCapacity);"
    "cycles=@(Get-CimInstance -Namespace root/wmi -ClassName BatteryCycleCount | Select-Object CycleCount);"
    "status=@(Get-CimInstance -Namespace root/wmi -ClassName BatteryStatus | Select-Object Voltage,RemainingCapacity,"
    "Charging,Discharging,ChargeRate,DischargeRate,PowerOnline);"
    "win32=@(Get-CimInstance -ClassName Win32_Battery | Select-Object Name,DeviceID,Chemistry,DesignVoltage,"
    "EstimatedChargeRemaining,BatteryStatus)}"
)


def parse_windows_batteries(data: dict | None) -> list[BatteryRaw]:
    """Build BatteryRaw items from the decoded output of WINDOWS_BATTERY_SCRIPT."""
    if not isinstance(data, dict):
        return []
    static = as_list(data.get("static"))
    full = as_list(data.get("full"))
    cycles = as_list(data.get("cycles"))
    status = as_list(data.get("status"))
    win32 = as_list(data.get("win32"))
    count = max(len(static), len(full), len(status), len(win32))
    result: list[BatteryRaw] = []

    def at(items: list, index: int) -> dict:
        return items[index] if index < len(items) and isinstance(items[index], dict) else {}

    for i in range(count):
        s, f, c, t, w = at(static, i), at(full, i), at(cycles, i), at(status, i), at(win32, i)
        raw = BatteryRaw(name=str(w.get("Name") or s.get("DeviceName") or f"Battery {i}"), source="WMI (root/wmi, Win32_Battery)")
        raw.manufacturer = s.get("ManufactureName") or None
        raw.model = s.get("DeviceName") or w.get("DeviceID") or None
        raw.serial = s.get("SerialNumber") or None
        chem = w.get("Chemistry")
        raw.technology = _WIN_CHEMISTRY.get(chem) if isinstance(chem, int) else None
        if isinstance(w.get("EstimatedChargeRemaining"), (int, float)):
            raw.percent = float(w["EstimatedChargeRemaining"])
        design = s.get("DesignedCapacity")
        if isinstance(design, (int, float)) and design > 0:
            raw.energy_design_wh = design / 1000.0
        full_cap = f.get("FullChargedCapacity")
        if isinstance(full_cap, (int, float)) and full_cap > 0:
            raw.energy_full_wh = full_cap / 1000.0
        remaining = t.get("RemainingCapacity")
        if isinstance(remaining, (int, float)):
            raw.energy_now_wh = remaining / 1000.0
        voltage = t.get("Voltage")
        if isinstance(voltage, (int, float)) and voltage > 0:
            raw.voltage_v = voltage / 1000.0
        design_v = w.get("DesignVoltage")
        if isinstance(design_v, (int, float)) and design_v > 0:
            raw.voltage_design_v = design_v / 1000.0
        cycle = c.get("CycleCount")
        if isinstance(cycle, int) and cycle >= 0:
            raw.cycle_count = cycle
        charging, discharging = t.get("Charging"), t.get("Discharging")
        charge_rate, discharge_rate = t.get("ChargeRate"), t.get("DischargeRate")
        if charging:
            raw.status = "Charging"
        elif discharging:
            raw.status = "Discharging"
        elif isinstance(w.get("BatteryStatus"), int):
            raw.status = _WIN_STATUS.get(w["BatteryStatus"])
        rate = charge_rate if charging else discharge_rate
        if isinstance(rate, (int, float)) and rate:
            raw.power_w = abs(rate) / 1000.0
        if "PowerOnline" in t:
            raw.external_power = bool(t.get("PowerOnline"))
        result.append(raw)
    return result


# ---------------------------------------------------------------- macOS

def parse_ioreg(text: str | None) -> dict[str, str]:
    """Parse the top-level '"Key" = value' pairs of an ioreg dump."""
    result: dict[str, str] = {}
    for line in (text or "").splitlines():
        match = re.match(r'[\s|]*"([^"]+)"\s*=\s*(.+?)\s*$', line)
        if match and match.group(1) not in result:
            result[match.group(1)] = match.group(2).strip('"')
    return result


def _int(value: str | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None


def parse_macos_battery(text: str | None) -> list[BatteryRaw]:
    info = parse_ioreg(text)
    if not info:
        return []
    raw = BatteryRaw(name="InternalBattery", source="ioreg AppleSmartBattery")
    voltage_mv = _int(info.get("Voltage"))
    raw.voltage_v = None if voltage_mv is None else voltage_mv / 1000.0
    ref_v = raw.voltage_v

    def energy(mah: int | None) -> float | None:
        return None if mah is None or not ref_v else mah / 1000.0 * ref_v

    now = _int(info.get("AppleRawCurrentCapacity"))
    full = _int(info.get("AppleRawMaxCapacity"))
    design = _int(info.get("DesignCapacity"))
    if now is None:
        now = _int(info.get("CurrentCapacity"))
    if full is None:
        candidate = _int(info.get("MaxCapacity"))
        full = candidate if candidate is not None and candidate > 100 else None
    raw.energy_now_wh, raw.energy_full_wh, raw.energy_design_wh = energy(now), energy(full), energy(design)
    if now is not None and full:
        raw.percent = min(100.0, now / full * 100.0)
    amperage = _int(info.get("Amperage"))
    if amperage is not None and ref_v:
        raw.power_w = abs(to_signed64(amperage)) / 1000.0 * ref_v
    raw.cycle_count = _int(info.get("CycleCount"))
    temp = _int(info.get("Temperature"))
    raw.temperature_c = None if temp is None else temp / 100.0
    raw.serial = info.get("Serial") or None
    raw.model = info.get("DeviceName") or None
    raw.manufacturer = info.get("Manufacturer") or None
    raw.external_power = info.get("ExternalConnected") == "Yes"
    if info.get("FullyCharged") == "Yes":
        raw.status = "Full"
    elif info.get("IsCharging") == "Yes":
        raw.status = "Charging"
    else:
        raw.status = "Discharging" if not raw.external_power else "Not charging"
    return [raw]
