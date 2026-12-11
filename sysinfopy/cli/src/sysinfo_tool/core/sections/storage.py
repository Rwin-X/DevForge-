"""Storage section."""

from __future__ import annotations

import json
import os

import psutil

from ..formatting import fmt_bool, fmt_bytes_exact, fmt_duration, fmt_percent
from ..report import Section
from ..util import IS_LINUX, IS_MAC, IS_WINDOWS, as_list, powershell_json, run_command

LSBLK_COLUMNS = "NAME,TYPE,SIZE,MODEL,VENDOR,SERIAL,ROTA,TRAN,RM,RO,WWN,REV"


def parse_lsblk(text: str | None) -> list[dict]:
    """Return the physical disks (type 'disk') from 'lsblk -J -b' output."""
    try:
        devices = json.loads(text or "{}").get("blockdevices", [])
    except ValueError:
        return []
    disks = []
    for dev in devices:
        if isinstance(dev, dict) and dev.get("type") == "disk":
            disks.append(dev)
    return disks


def _to_int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _truthy(value) -> bool | None:
    if value in (True, 1, "1", "true"):
        return True
    if value in (False, 0, "0", "false"):
        return False
    return None


def collect(context: dict | None = None) -> Section:
    section = Section("storage", "Storage")
    _physical_disks(section)

    for part in psutil.disk_partitions(all=False):
        group = section.group(f"Volume {part.mountpoint}")
        group.add("Device", part.device)
        group.add("File system", part.fstype or None)
        group.add("Mount options", part.opts or None)
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except (PermissionError, OSError):
            group.add("Usage", "Not accessible")
            continue
        group.add("Total", fmt_bytes_exact(usage.total))
        group.add("Used", fmt_bytes_exact(usage.used))
        group.add("Free", fmt_bytes_exact(usage.free))
        group.add("Usage", fmt_percent(usage.percent))
        if hasattr(os, "statvfs"):
            try:
                st = os.statvfs(part.mountpoint)
                if st.f_files:
                    group.add("Inodes (used / total)", f"{st.f_files - st.f_ffree:,} / {st.f_files:,}")
            except OSError:
                pass

    try:
        counters = psutil.disk_io_counters(perdisk=True) or {}
    except (OSError, RuntimeError):
        counters = {}
    for name, c in sorted(counters.items()):
        if c.read_count == 0 and c.write_count == 0:
            continue
        group = section.group(f"I/O counters since boot: {name}")
        group.add("Read operations", f"{c.read_count:,}")
        group.add("Write operations", f"{c.write_count:,}")
        group.add("Data read", fmt_bytes_exact(c.read_bytes))
        group.add("Data written", fmt_bytes_exact(c.write_bytes))
        if hasattr(c, "read_time"):
            group.add("Time spent reading", fmt_duration(c.read_time / 1000))
            group.add("Time spent writing", fmt_duration(c.write_time / 1000))
        if hasattr(c, "busy_time"):
            group.add("Busy time", fmt_duration(c.busy_time / 1000))
    return section.prune()


def _physical_disks(section: Section) -> None:
    if IS_LINUX:
        text = run_command(["lsblk", "-J", "-b", "-o", LSBLK_COLUMNS])
        disks = parse_lsblk(text)
        if not disks:
            section.note("lsblk returned no physical disk information.")
        for disk in disks:
            group = section.group(f"Disk /dev/{disk.get('name')}")
            group.add("Model", (disk.get("model") or "").strip())
            group.add("Vendor", (disk.get("vendor") or "").strip())
            group.add("Serial number", disk.get("serial"))
            group.add("Firmware revision", disk.get("rev"))
            group.add("WWN", disk.get("wwn"))
            group.add("Capacity", fmt_bytes_exact(_to_int(disk.get("size"))))
            rota = _truthy(disk.get("rota"))
            if rota is not None:
                group.add("Media", "Rotational (HDD)" if rota else "Solid state (SSD/NVMe/flash)")
            group.add("Transport", disk.get("tran"))
            group.add("Removable", fmt_bool(_truthy(disk.get("rm"))) if disk.get("rm") is not None else None)
            group.add("Read-only", fmt_bool(_truthy(disk.get("ro"))) if disk.get("ro") is not None else None)
            group.add("Partitions", len(disk.get("children") or []))
    elif IS_WINDOWS:
        drives = [d for d in as_list(powershell_json(
            "Get-CimInstance Win32_DiskDrive | Select-Object Model,Size,InterfaceType,MediaType,SerialNumber,"
            "FirmwareRevision,Partitions,Index,PNPDeviceID")) if isinstance(d, dict)]
        if not drives:
            section.note("Physical disk information could not be read from WMI.")
        for d in drives:
            group = section.group(f"Disk {d.get('Index')}")
            group.add("Model", d.get("Model"))
            group.add("Serial number", str(d.get("SerialNumber") or "").strip())
            group.add("Firmware revision", d.get("FirmwareRevision"))
            group.add("Capacity", fmt_bytes_exact(_to_int(d.get("Size"))))
            group.add("Media type", d.get("MediaType"))
            group.add("Interface", d.get("InterfaceType"))
            group.add("Partitions", d.get("Partitions"))
    elif IS_MAC:
        for data_type, key in (("SPNVMeDataType", "SPNVMeDataType"), ("SPSerialATADataType", "SPSerialATADataType")):
            text = run_command(["system_profiler", data_type, "-json"], timeout=20)
            try:
                controllers = json.loads(text or "{}").get(key, [])
            except ValueError:
                controllers = []
            for controller in controllers:
                for item in controller.get("_items", []) if isinstance(controller, dict) else []:
                    group = section.group(f"Disk {item.get('_name', '')}")
                    group.add("Model", item.get("device_model") or item.get("_name"))
                    group.add("Serial number", item.get("device_serial"))
                    group.add("Firmware revision", item.get("device_revision"))
                    group.add("Capacity", item.get("size"))
                    group.add("SMART status", item.get("smart_status"))
                    group.add("TRIM support", item.get("spnvme_trim_support") or item.get("spsata_trim_support"))
