"""Memory section."""

from __future__ import annotations

import os

import psutil

from ..formatting import NA, fmt_bytes_exact, fmt_freq, fmt_percent
from ..report import Section
from ..util import IS_LINUX, IS_MAC, IS_WINDOWS, as_list, is_elevated, powershell_json, read_text, run_command

MEMINFO_KEYS = (
    ("Buffers", "Buffers"), ("Cached", "Cached"), ("Swap cached", "SwapCached"),
    ("Active", "Active"), ("Inactive", "Inactive"), ("Anonymous pages", "AnonPages"),
    ("Mapped files", "Mapped"), ("Shared (tmpfs)", "Shmem"), ("Dirty pages", "Dirty"),
    ("Writeback", "Writeback"), ("Slab", "Slab"), ("Slab reclaimable", "SReclaimable"),
    ("Slab unreclaimable", "SUnreclaim"), ("Kernel stacks", "KernelStack"),
    ("Page tables", "PageTables"), ("Commit limit", "CommitLimit"), ("Committed address space", "Committed_AS"),
)
SMBIOS_MEMORY_TYPE = {20: "DDR", 21: "DDR2", 24: "DDR3", 26: "DDR4", 34: "DDR5", 35: "LPDDR5"}
FORM_FACTOR = {8: "DIMM", 12: "SODIMM", 13: "SRIMM", 15: "FB-DIMM"}


def parse_meminfo(text: str | None) -> dict[str, int]:
    """Parse /proc/meminfo. Values with a kB unit are converted to bytes."""
    result: dict[str, int] = {}
    for line in (text or "").splitlines():
        key, _, rest = line.partition(":")
        parts = rest.split()
        if not parts:
            continue
        try:
            number = int(parts[0])
        except ValueError:
            continue
        result[key.strip()] = number * 1024 if len(parts) > 1 and parts[1].lower() == "kb" else number
    return result


def parse_dmidecode_memory(text: str | None) -> list[dict[str, str]]:
    """Parse 'dmidecode -t memory' into one dict per populated memory device."""
    devices: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for line in (text or "").splitlines():
        if line.startswith("Memory Device"):
            current = {}
            devices.append(current)
        elif current is not None and ":" in line and line.startswith("\t"):
            key, _, value = line.strip().partition(":")
            current.setdefault(key.strip(), value.strip())
        elif not line.strip():
            current = None
    return [d for d in devices if d.get("Size") and not d["Size"].lower().startswith("no module")]


def _flatten(item: dict, prefix: str = "") -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    for key, value in item.items():
        if isinstance(value, dict):
            rows.extend(_flatten(value, f"{prefix}{key} / "))
        elif isinstance(value, list):
            continue
        else:
            rows.append((f"{prefix}{key}".lstrip("_").replace("_", " "), str(value)))
    return rows


def collect(context: dict | None = None) -> Section:
    section = Section("memory", "Memory")
    vm = psutil.virtual_memory()
    ram = section.group("Physical memory (RAM)")
    ram.add("Total", fmt_bytes_exact(vm.total))
    ram.add("Used", fmt_bytes_exact(vm.used))
    ram.add("Available", fmt_bytes_exact(vm.available))
    ram.add("Free", fmt_bytes_exact(vm.free))
    ram.add("Usage", fmt_percent(vm.percent))
    for name in ("active", "inactive", "buffers", "cached", "shared", "slab", "wired"):
        value = getattr(vm, name, None)
        if value is not None:
            ram.add(name.capitalize(), fmt_bytes_exact(value))

    swap = section.group("Swap / page file")
    sm = psutil.swap_memory()
    swap.add("Total", fmt_bytes_exact(sm.total))
    swap.add("Used", fmt_bytes_exact(sm.used))
    swap.add("Free", fmt_bytes_exact(sm.free))
    swap.add("Usage", fmt_percent(sm.percent))
    swap.add("Swapped in since boot", fmt_bytes_exact(sm.sin))
    swap.add("Swapped out since boot", fmt_bytes_exact(sm.sout))

    if IS_LINUX:
        info = parse_meminfo(read_text("/proc/meminfo", 131072))
        kernel = section.group("Kernel memory accounting (/proc/meminfo)")
        for label, key in MEMINFO_KEYS:
            if key in info:
                kernel.add(label, fmt_bytes_exact(info[key]))
        if info.get("HugePages_Total"):
            kernel.add("Huge pages (total / free)", f"{info['HugePages_Total']} / {info.get('HugePages_Free', 0)}")
            kernel.add("Huge page size", fmt_bytes_exact(info.get("Hugepagesize")))
        if info.get("HardwareCorrupted"):
            kernel.add("Hardware corrupted", fmt_bytes_exact(info["HardwareCorrupted"]))
        _linux_modules(section)
    elif IS_WINDOWS:
        _windows_modules(section)
    elif IS_MAC:
        _mac_modules(section)
    return section.prune()


def _linux_modules(section: Section) -> None:
    if not is_elevated():
        section.note("Physical memory module details (slots, speed, part numbers) require root privileges on Linux.")
        return
    devices = parse_dmidecode_memory(run_command(["dmidecode", "-t", "memory"]))
    if not devices:
        section.note("dmidecode did not return memory module information.")
        return
    for index, dev in enumerate(devices, 1):
        group = section.group(f"Memory module {index}: {dev.get('Locator', 'unknown slot')}")
        group.add("Size", dev.get("Size"))
        group.add("Type", dev.get("Type"))
        group.add("Form factor", dev.get("Form Factor"))
        group.add("Rated speed", dev.get("Speed"))
        group.add("Configured speed", dev.get("Configured Memory Speed"))
        group.add("Manufacturer", dev.get("Manufacturer"))
        group.add("Part number", dev.get("Part Number"))
        group.add("Serial number", dev.get("Serial Number"))
        group.add("Bank", dev.get("Bank Locator"))
        group.add("Rank", dev.get("Rank"))


def _windows_modules(section: Section) -> None:
    modules = [m for m in as_list(powershell_json(
        "Get-CimInstance Win32_PhysicalMemory | Select-Object Capacity,Speed,ConfiguredClockSpeed,"
        "Manufacturer,PartNumber,SerialNumber,DeviceLocator,BankLabel,SMBIOSMemoryType,FormFactor,ConfiguredVoltage"
    )) if isinstance(m, dict)]
    if not modules:
        section.note("Physical memory module details could not be read from WMI.")
        return
    for index, mod in enumerate(modules, 1):
        group = section.group(f"Memory module {index}: {mod.get('DeviceLocator') or 'unknown slot'}")
        group.add("Capacity", fmt_bytes_exact(int(mod["Capacity"])) if mod.get("Capacity") else None)
        group.add("Type", SMBIOS_MEMORY_TYPE.get(mod.get("SMBIOSMemoryType"), mod.get("SMBIOSMemoryType")))
        group.add("Form factor", FORM_FACTOR.get(mod.get("FormFactor"), mod.get("FormFactor")))
        group.add("Rated speed", fmt_freq(mod.get("Speed")).replace("MHz", "MT/s") if mod.get("Speed") else None)
        group.add("Configured speed", f"{mod['ConfiguredClockSpeed']} MT/s" if mod.get("ConfiguredClockSpeed") else None)
        group.add("Configured voltage", f"{mod['ConfiguredVoltage'] / 1000:.2f} V" if mod.get("ConfiguredVoltage") else None)
        group.add("Manufacturer", str(mod.get("Manufacturer") or "").strip())
        group.add("Part number", str(mod.get("PartNumber") or "").strip())
        group.add("Serial number", str(mod.get("SerialNumber") or "").strip())
        group.add("Bank", mod.get("BankLabel"))


def _mac_modules(section: Section) -> None:
    import json

    text = run_command(["system_profiler", "SPMemoryDataType", "-json"], timeout=20)
    try:
        items = json.loads(text or "{}").get("SPMemoryDataType", [])
    except ValueError:
        items = []
    shown = False
    for index, item in enumerate(items, 1):
        if not isinstance(item, dict):
            continue
        group = section.group(f"Memory information {index}")
        for label, value in _flatten(item):
            group.add(label, value)
        shown = True
    if not shown:
        section.note("system_profiler did not return memory information.")
