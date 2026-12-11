"""Operating system, firmware and platform section."""

from __future__ import annotations

import getpass
import locale
import os
import platform
import sys
import time

import psutil

from ..formatting import fmt_bool, fmt_bytes_exact, fmt_duration, fmt_timestamp
from ..report import Section
from ..util import IS_LINUX, IS_MAC, IS_WINDOWS, as_list, is_elevated, parse_key_value, powershell_json, read_text, run_command

CHASSIS = {
    1: "Other", 2: "Unknown", 3: "Desktop", 4: "Low-profile desktop", 5: "Pizza box", 6: "Mini tower",
    7: "Tower", 8: "Portable", 9: "Laptop", 10: "Notebook", 11: "Handheld", 12: "Docking station",
    13: "All-in-one", 14: "Sub-notebook", 15: "Space-saving", 16: "Lunch box", 17: "Main server chassis",
    23: "Rack-mount", 24: "Sealed-case PC", 30: "Tablet", 31: "Convertible", 32: "Detachable",
    35: "Mini PC", 36: "Stick PC",
}
DMI_FIELDS = (
    ("System vendor", "sys_vendor"), ("Product name", "product_name"), ("Product version", "product_version"),
    ("Product family", "product_family"), ("Product serial", "product_serial"), ("Board vendor", "board_vendor"),
    ("Board name", "board_name"), ("Board version", "board_version"), ("Board serial", "board_serial"),
    ("BIOS vendor", "bios_vendor"), ("BIOS version", "bios_version"), ("BIOS date", "bios_date"),
)
EFI_SECURE_BOOT = "/sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"


def parse_os_release(text: str | None) -> dict[str, str]:
    result = {}
    for line in (text or "").splitlines():
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        key, _, value = line.partition("=")
        result[key.strip()] = value.strip().strip('"').strip("'")
    return result


def secure_boot_state(path: str = EFI_SECURE_BOOT) -> bool | None:
    """Return the Secure Boot flag from the EFI variable, or None when unreadable."""
    try:
        with open(path, "rb") as handle:
            data = handle.read(8)
    except OSError:
        return None
    return bool(data[4]) if len(data) >= 5 else None


def collect(context: dict | None = None) -> Section:
    section = Section("system", "System")
    osg = section.group("Operating system")
    hw = section.group("Hardware platform")
    fw = section.group("Firmware and security")

    osg.add("System", platform.system())
    osg.add("Release", platform.release())
    osg.add("Version", platform.version())
    osg.add("Architecture", " / ".join(x for x in platform.architecture() if x))
    osg.add("Machine", platform.machine())
    osg.add("Host name", platform.node())

    if IS_LINUX:
        rel = parse_os_release(read_text("/etc/os-release"))
        osg.add("Distribution", rel.get("PRETTY_NAME"))
        osg.add("Distribution ID", rel.get("ID"))
        osg.add("Based on", rel.get("ID_LIKE"))
        osg.add("Build ID", rel.get("BUILD_ID"))
        for label, name in DMI_FIELDS:
            hw.add(label, read_text(f"/sys/class/dmi/id/{name}"))
        chassis = read_text("/sys/class/dmi/id/chassis_type")
        if chassis and chassis.isdigit():
            hw.add("Chassis type", CHASSIS.get(int(chassis), chassis))
        efi = os.path.isdir("/sys/firmware/efi")
        fw.add("Boot mode", "UEFI" if efi else "Legacy BIOS")
        if efi:
            sb = secure_boot_state()
            fw.add("Secure Boot", fmt_bool(sb, "Enabled", "Disabled") if sb is not None else None)
        virt = run_command(["systemd-detect-virt"])
        fw.add("Virtualization / container", virt)
        if read_text("/sys/class/dmi/id/product_serial") is None:
            section.note("Serial numbers in the DMI tables are readable only with root privileges on Linux.")
    elif IS_WINDOWS:
        data = powershell_json(
            "[pscustomobject]@{"
            "os=(Get-CimInstance Win32_OperatingSystem | Select-Object Caption,Version,BuildNumber,OSArchitecture);"
            "cs=(Get-CimInstance Win32_ComputerSystem | Select-Object Manufacturer,Model,SystemType,Domain,HypervisorPresent);"
            "bios=(Get-CimInstance Win32_BIOS | Select-Object Manufacturer,SMBIOSBIOSVersion,SerialNumber);"
            "board=(Get-CimInstance Win32_BaseBoard | Select-Object Manufacturer,Product,SerialNumber)}")
        data = data if isinstance(data, dict) else {}
        o, cs, bios, board = (data.get(k) or {} for k in ("os", "cs", "bios", "board"))
        osg.add("Edition", o.get("Caption"))
        osg.add("Build number", o.get("BuildNumber"))
        osg.add("Registered architecture", o.get("OSArchitecture"))
        hw.add("System manufacturer", cs.get("Manufacturer"))
        hw.add("System model", cs.get("Model"))
        hw.add("System type", cs.get("SystemType"))
        hw.add("Domain / workgroup", cs.get("Domain"))
        hw.add("Board manufacturer", board.get("Manufacturer"))
        hw.add("Board product", board.get("Product"))
        hw.add("Board serial", board.get("SerialNumber"))
        fw.add("BIOS manufacturer", bios.get("Manufacturer"))
        fw.add("BIOS version", bios.get("SMBIOSBIOSVersion"))
        fw.add("BIOS serial", bios.get("SerialNumber"))
        if cs.get("HypervisorPresent") is not None:
            fw.add("Hypervisor present", fmt_bool(cs.get("HypervisorPresent")))
        sb = powershell_json("Confirm-SecureBootUEFI")
        if isinstance(sb, bool):
            fw.add("Secure Boot", fmt_bool(sb, "Enabled", "Disabled"))
    elif IS_MAC:
        ver = parse_key_value(run_command(["sw_vers"]))
        osg.add("Product", ver.get("ProductName"))
        osg.add("Product version", ver.get("ProductVersion"))
        osg.add("Build version", ver.get("BuildVersion"))
        import json

        text = run_command(["system_profiler", "SPHardwareDataType", "-json"], timeout=20)
        try:
            items = json.loads(text or "{}").get("SPHardwareDataType", [])
        except ValueError:
            items = []
        h = items[0] if items and isinstance(items[0], dict) else {}
        hw.add("Model name", h.get("machine_name"))
        hw.add("Model identifier", h.get("machine_model"))
        hw.add("Chip / processor", h.get("chip_type") or h.get("cpu_type"))
        hw.add("Serial number", h.get("serial_number"))
        fw.add("Boot ROM / firmware", h.get("boot_rom_version"))

    fw.add("Running with elevated privileges", fmt_bool(is_elevated()))

    runtime = section.group("Session")
    runtime.add("User", _user())
    runtime.add("Boot time", fmt_timestamp(psutil.boot_time()))
    runtime.add("Uptime", fmt_duration(time.time() - psutil.boot_time()))
    for u in psutil.users():
        runtime.add("Logged-in user", f"{u.name} on {u.terminal or 'console'} since {fmt_timestamp(u.started)}")
    runtime.add("Time zone", f"{time.tzname[0]} (UTC offset {-time.timezone // 3600:+d} h)")
    try:
        runtime.add("Locale", ".".join(x for x in locale.getlocale() if x))
    except (ValueError, TypeError):
        pass
    runtime.add("File system encoding", sys.getfilesystemencoding())
    runtime.add("Process count", len(psutil.pids()))

    py = section.group("Python runtime")
    py.add("Implementation", platform.python_implementation())
    py.add("Version", platform.python_version())
    py.add("Compiler", platform.python_compiler())
    py.add("Executable", sys.executable)
    return section.prune()


def _user() -> str | None:
    try:
        return getpass.getuser()
    except (KeyError, OSError):
        return None
