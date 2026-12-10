"""CPU section."""

from __future__ import annotations

import glob
import os
import platform

import psutil

from ..formatting import NA, fmt_bool, fmt_duration, fmt_freq
from ..report import Section
from ..util import IS_LINUX, IS_MAC, IS_WINDOWS, as_list, parse_key_value, powershell_json, read_text, run_command

SYSCTL_KEYS = {
    "brand": "machdep.cpu.brand_string",
    "vendor": "machdep.cpu.vendor",
    "family": "machdep.cpu.family",
    "model": "machdep.cpu.model",
    "stepping": "machdep.cpu.stepping",
    "l1d": "hw.l1dcachesize",
    "l1i": "hw.l1icachesize",
    "l2": "hw.l2cachesize",
    "l3": "hw.l3cachesize",
    "features": "machdep.cpu.features",
}


def _size(value) -> str | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    if number <= 0:
        return None
    if number >= 1024 * 1024:
        return f"{number / (1024 * 1024):g} MiB"
    return f"{number / 1024:g} KiB"


def _linux_identity() -> dict:
    data = parse_key_value(run_command(["lscpu"], env_extra={"LC_ALL": "C"}))
    if not data:
        data = parse_key_value(read_text("/proc/cpuinfo", 262144))
        data.setdefault("Model name", data.get("model name", ""))
        data.setdefault("Vendor ID", data.get("vendor_id", ""))
        data.setdefault("Flags", data.get("flags", data.get("Features", "")))
    return data


def _mac_identity() -> dict:
    result = {}
    for name, key in SYSCTL_KEYS.items():
        value = run_command(["sysctl", "-n", key])
        if value:
            result[name] = value
    return result


def collect(context: dict | None = None) -> Section:
    section = Section("cpu", "CPU")
    ident = section.group("Identity")
    flags_text = ""
    cache = section.group("Caches")

    if IS_LINUX:
        d = _linux_identity()
        ident.add("Model", d.get("Model name"))
        ident.add("Vendor", d.get("Vendor ID"))
        ident.add("Architecture", d.get("Architecture") or platform.machine())
        ident.add("Family / Model / Stepping", " / ".join(d[k] for k in ("CPU family", "Model", "Stepping") if d.get(k)))
        ident.add("Sockets", d.get("Socket(s)"))
        ident.add("Cores per socket", d.get("Core(s) per socket"))
        ident.add("Threads per core", d.get("Thread(s) per core"))
        ident.add("Byte order", d.get("Byte Order"))
        ident.add("Address sizes", d.get("Address sizes"))
        ident.add("BogoMIPS", d.get("BogoMIPS"))
        ident.add("Virtualization support", d.get("Virtualization"))
        ident.add("Hypervisor", d.get("Hypervisor vendor"))
        for label, key in (("L1 data", "L1d cache"), ("L1 instruction", "L1i cache"), ("L2", "L2 cache"), ("L3", "L3 cache")):
            cache.add(label, d.get(key))
        flags_text = d.get("Flags") or d.get("Features") or ""
    elif IS_WINDOWS:
        items = [i for i in as_list(powershell_json(
            "Get-CimInstance Win32_Processor | Select-Object Name,Manufacturer,NumberOfCores,"
            "NumberOfLogicalProcessors,MaxClockSpeed,L2CacheSize,L3CacheSize,SocketDesignation,"
            "VirtualizationFirmwareEnabled,Description,ProcessorId")) if isinstance(i, dict)]
        if items:
            first = items[0]
            ident.add("Model", str(first.get("Name", "")).strip())
            ident.add("Vendor", first.get("Manufacturer"))
            ident.add("Architecture", platform.machine())
            ident.add("Description", first.get("Description"))
            ident.add("Processor ID", first.get("ProcessorId"))
            ident.add("Sockets", len(items))
            ident.add("Socket designation", first.get("SocketDesignation"))
            ident.add("Rated maximum clock", fmt_freq(first.get("MaxClockSpeed")))
            if first.get("VirtualizationFirmwareEnabled") is not None:
                ident.add("Virtualization enabled in firmware", fmt_bool(first.get("VirtualizationFirmwareEnabled")))
            l2 = first.get("L2CacheSize")
            l3 = first.get("L3CacheSize")
            cache.add("L2 (per socket)", _size(int(l2) * 1024) if l2 else None)
            cache.add("L3 (per socket)", _size(int(l3) * 1024) if l3 else None)
    elif IS_MAC:
        d = _mac_identity()
        ident.add("Model", d.get("brand"))
        ident.add("Vendor", d.get("vendor"))
        ident.add("Architecture", platform.machine())
        ident.add("Family / Model / Stepping", " / ".join(d[k] for k in ("family", "model", "stepping") if d.get(k)))
        for label, key in (("L1 data", "l1d"), ("L1 instruction", "l1i"), ("L2", "l2"), ("L3", "l3")):
            cache.add(label, _size(d.get(key)))
        flags_text = d.get("features", "")
    if not ident.rows:
        ident.add("Model", platform.processor() or None)
        ident.add("Architecture", platform.machine())

    counts = section.group("Cores")
    counts.add("Physical cores", psutil.cpu_count(logical=False), show_na=True)
    counts.add("Logical processors", psutil.cpu_count(logical=True), show_na=True)
    try:
        counts.add("Processors usable by this process", len(os.sched_getaffinity(0)))
    except (AttributeError, OSError):
        pass

    freq_group = section.group("Frequency")
    freq = psutil.cpu_freq()
    if freq:
        freq_group.add("Current", fmt_freq(freq.current))
        freq_group.add("Minimum", fmt_freq(freq.min))
        freq_group.add("Maximum", fmt_freq(freq.max))
    if IS_LINUX:
        base = "/sys/devices/system/cpu/cpu0/cpufreq/"
        freq_group.add("Scaling driver", read_text(base + "scaling_driver"))
        freq_group.add("Scaling governor", read_text(base + "scaling_governor"))
        freq_group.add("Available governors", read_text(base + "scaling_available_governors"))
        no_turbo = read_text("/sys/devices/system/cpu/intel_pstate/no_turbo")
        if no_turbo in ("0", "1"):
            freq_group.add("Turbo boost", "Disabled" if no_turbo == "1" else "Enabled")
        else:
            boost = read_text("/sys/devices/system/cpu/cpufreq/boost")
            if boost in ("0", "1"):
                freq_group.add("Boost", "Enabled" if boost == "1" else "Disabled")
    if not freq:
        section.note("Clock frequency is not reported by this system.")

    stats_group = section.group("Counters since boot")
    stats = psutil.cpu_stats()
    stats_group.add("Context switches", f"{stats.ctx_switches:,}")
    stats_group.add("Interrupts", f"{stats.interrupts:,}")
    stats_group.add("Soft interrupts", f"{stats.soft_interrupts:,}")
    if stats.syscalls:
        stats_group.add("System calls", f"{stats.syscalls:,}")

    times_group = section.group("Accumulated CPU time (all cores)")
    for field in psutil.cpu_times()._fields:
        times_group.add(field.replace("_", " ").capitalize(), fmt_duration(getattr(psutil.cpu_times(), field)))

    load = section.group("Load average")
    try:
        one, five, fifteen = psutil.getloadavg()
        load.add("1 minute", f"{one:.2f}")
        load.add("5 minutes", f"{five:.2f}")
        load.add("15 minutes", f"{fifteen:.2f}")
    except (AttributeError, OSError):
        pass

    if IS_LINUX:
        vuln = section.group("Hardware vulnerability mitigations")
        for path in sorted(glob.glob("/sys/devices/system/cpu/vulnerabilities/*")):
            vuln.add(os.path.basename(path).replace("_", " ").capitalize(), read_text(path))
    if flags_text:
        features = section.group("Instruction set features")
        features.add("Count", len(flags_text.split()))
        features.add("Flags", flags_text)
    return section.prune()
