"""Graphics adapters and displays section."""

from __future__ import annotations

import glob
import json
import os
import shlex

from ..formatting import fmt_bytes_exact
from ..report import Section
from ..util import IS_LINUX, IS_MAC, IS_WINDOWS, as_list, powershell_json, read_int, read_text, run_command

GPU_CLASSES = ("VGA compatible controller", "3D controller", "Display controller")
NVIDIA_FIELDS = (
    "name", "driver_version", "memory.total", "memory.used", "temperature.gpu",
    "utilization.gpu", "power.draw", "clocks.gr", "clocks.mem", "pcie.link.gen.current", "pcie.link.width.current",
)


def parse_lspci_mm(text: str | None) -> list[dict[str, str]]:
    """Parse 'lspci -mm' and keep display-class devices."""
    devices = []
    for line in (text or "").splitlines():
        try:
            parts = shlex.split(line)
        except ValueError:
            continue
        if len(parts) >= 4 and parts[1] in GPU_CLASSES:
            devices.append({"slot": parts[0], "class": parts[1], "vendor": parts[2], "device": parts[3]})
    return devices


def parse_nvidia_csv(text: str | None) -> list[dict[str, str]]:
    result = []
    for line in (text or "").splitlines():
        values = [v.strip() for v in line.split(",")]
        if len(values) == len(NVIDIA_FIELDS):
            result.append(dict(zip(NVIDIA_FIELDS, values)))
    return result


def collect(context: dict | None = None) -> Section:
    section = Section("graphics", "Graphics & Displays")
    if IS_LINUX:
        _linux_gpus(section)
    elif IS_WINDOWS:
        _windows_gpus(section)
    elif IS_MAC:
        _mac_gpus(section)
    _screens(section, (context or {}).get("screens") or [])
    return section.prune()


def _linux_gpus(section: Section) -> None:
    for dev in parse_lspci_mm(run_command(["lspci", "-mm"])):
        group = section.group(f"Graphics adapter {dev['slot']}")
        group.add("Name", dev["device"])
        group.add("Vendor", dev["vendor"])
        group.add("Class", dev["class"])
    for card in sorted(glob.glob("/sys/class/drm/card[0-9]")):
        dev_dir = os.path.join(card, "device")
        vram_total = read_int(os.path.join(dev_dir, "mem_info_vram_total"))
        if vram_total is None:
            continue
        group = section.group(f"AMD GPU {os.path.basename(card)} (sysfs)")
        group.add("Video memory total", fmt_bytes_exact(vram_total))
        group.add("Video memory used", fmt_bytes_exact(read_int(os.path.join(dev_dir, "mem_info_vram_used"))))
        busy = read_int(os.path.join(dev_dir, "gpu_busy_percent"))
        group.add("Utilization", f"{busy} %" if busy is not None else None)
    nvidia = parse_nvidia_csv(run_command(
        ["nvidia-smi", f"--query-gpu={','.join(NVIDIA_FIELDS)}", "--format=csv,noheader,nounits"]))
    for index, gpu in enumerate(nvidia):
        group = section.group(f"NVIDIA GPU {index}")
        group.add("Name", gpu["name"])
        group.add("Driver version", gpu["driver_version"])
        group.add("Memory total", f"{gpu['memory.total']} MiB")
        group.add("Memory used", f"{gpu['memory.used']} MiB")
        group.add("Temperature", f"{gpu['temperature.gpu']} \u00b0C")
        group.add("Utilization", f"{gpu['utilization.gpu']} %")
        group.add("Power draw", f"{gpu['power.draw']} W")
        group.add("Graphics clock", f"{gpu['clocks.gr']} MHz")
        group.add("Memory clock", f"{gpu['clocks.mem']} MHz")
        group.add("PCIe link", f"Gen {gpu['pcie.link.gen.current']} x{gpu['pcie.link.width.current']}")
    if not section.groups:
        section.note("No graphics adapter was reported (lspci missing or running without a PCI bus, e.g. in a container).")


def _windows_gpus(section: Section) -> None:
    items = [g for g in as_list(powershell_json(
        "Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM,DriverVersion,DriverDate,"
        "VideoProcessor,CurrentHorizontalResolution,CurrentVerticalResolution,CurrentRefreshRate,Status")) if isinstance(g, dict)]
    for index, g in enumerate(items):
        group = section.group(f"Graphics adapter {index}")
        group.add("Name", g.get("Name"))
        group.add("Video processor", g.get("VideoProcessor"))
        group.add("Driver version", g.get("DriverVersion"))
        ram = g.get("AdapterRAM")
        group.add("Adapter RAM (32-bit field, may under-report above 4 GiB)", fmt_bytes_exact(int(ram)) if ram else None)
        if g.get("CurrentHorizontalResolution"):
            group.add("Current mode", f"{g['CurrentHorizontalResolution']} x {g['CurrentVerticalResolution']} @ {g.get('CurrentRefreshRate')} Hz")
        group.add("Status", g.get("Status"))


def _mac_gpus(section: Section) -> None:
    text = run_command(["system_profiler", "SPDisplaysDataType", "-json"], timeout=20)
    try:
        items = json.loads(text or "{}").get("SPDisplaysDataType", [])
    except ValueError:
        items = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        group = section.group(f"Graphics adapter {index}")
        group.add("Name", item.get("sppci_model") or item.get("_name"))
        group.add("Vendor", item.get("spdisplays_vendor"))
        group.add("Cores", item.get("sppci_cores"))
        group.add("Video memory", item.get("spdisplays_vram") or item.get("spdisplays_vram_shared"))
        group.add("Metal support", item.get("spdisplays_mtlgpufamilysupport"))


def _screens(section: Section, screens: list[dict]) -> None:
    for index, s in enumerate(screens):
        group = section.group(f"Display {index + 1}: {s.get('name', '')}")
        for label, key in (
            ("Primary", "primary"), ("Manufacturer", "manufacturer"), ("Model", "model"), ("Serial number", "serial"),
            ("Resolution", "resolution"), ("Available area", "available"), ("Physical size", "physical_mm"),
            ("Refresh rate", "refresh"), ("Logical DPI", "logical_dpi"), ("Physical DPI", "physical_dpi"),
            ("Device pixel ratio", "pixel_ratio"), ("Color depth", "depth"), ("Orientation", "orientation"),
        ):
            group.add(label, s.get(key))
