"""Tests for the pure-Python core. No display required."""

import os

import pytest

from sysinfo_tool.core.battery_model import (
    BatteryRaw, derive, parse_macos_battery, parse_windows_batteries, read_linux_power_supplies,
)
from sysinfo_tool.core.collect import collect_all, collect_section, section_keys
from sysinfo_tool.core.formatting import fmt_bytes, fmt_bytes_exact, fmt_duration, fmt_freq
from sysinfo_tool.core.live import LiveSampler, counter_rate
from sysinfo_tool.core.report import Group, Report, Section
from sysinfo_tool.core.sections import battery as battery_section
from sysinfo_tool.core.sections.graphics import parse_lspci_mm, parse_nvidia_csv
from sysinfo_tool.core.sections.memory import parse_dmidecode_memory, parse_meminfo
from sysinfo_tool.core.sections.network import parse_proc_route, parse_resolv_conf
from sysinfo_tool.core.sections.storage import parse_lsblk
from sysinfo_tool.core.sections.system import parse_os_release, secure_boot_state
from sysinfo_tool.core.util import parse_key_value, to_signed64


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def make_linux_battery(root, name="BAT0", **overrides):
    values = {
        "type": "Battery", "status": "Discharging", "capacity": "80", "technology": "Li-ion",
        "manufacturer": "ACME", "model_name": "X1", "serial_number": "123", "cycle_count": "312",
        "voltage_now": "11400000", "voltage_min_design": "11400000", "charge_full": "4000000",
        "charge_full_design": "5000000", "charge_now": "3200000", "current_now": "1500000",
        "temp": "312", "charge_control_end_threshold": "80",
    }
    values.update(overrides)
    for key, value in values.items():
        if value is not None:
            write(root / name / key, value + "\n")


def test_formatting():
    assert fmt_bytes(0) == "0 B"
    assert fmt_bytes(1536) == "1.50 KiB"
    assert fmt_bytes(None) == "Unavailable"
    assert "1,073,741,824 bytes" in fmt_bytes_exact(1 << 30)
    assert fmt_duration(90061) == "1 d 1 h 1 min 1 s"
    assert fmt_freq(3600) == "3.600 GHz"
    assert fmt_freq(800) == "800 MHz"


def test_linux_battery_charge_units(tmp_path):
    make_linux_battery(tmp_path)
    write(tmp_path / "AC" / "type", "Mains\n")
    write(tmp_path / "AC" / "online", "0\n")
    batteries, adapters = read_linux_power_supplies(str(tmp_path))
    assert len(batteries) == 1 and len(adapters) == 1
    b = batteries[0]
    assert b.percent == 80.0 and b.cycle_count == 312 and b.temperature_c == pytest.approx(31.2)
    assert b.energy_design_wh == pytest.approx(5.0 * 11.4)
    assert b.energy_full_wh == pytest.approx(4.0 * 11.4)
    assert b.power_w == pytest.approx(1.5 * 11.4)
    assert b.charge_stop_threshold == 80
    assert adapters[0].online is False
    m = derive(b)
    assert m.health_percent == pytest.approx(80.0)
    assert m.wear_percent == pytest.approx(20.0)
    assert m.time_to_empty_s == pytest.approx(3.2 * 11.4 / (1.5 * 11.4) * 3600)


def test_linux_battery_energy_units_and_charging(tmp_path):
    make_linux_battery(
        tmp_path, status="Charging", charge_full=None, charge_full_design=None, charge_now=None,
        current_now=None, energy_full="40000000", energy_full_design="50000000", energy_now="20000000",
        power_now="10000000",
    )
    b = read_linux_power_supplies(str(tmp_path))[0][0]
    assert b.energy_full_wh == pytest.approx(40.0)
    m = derive(b)
    assert m.time_to_full_s == pytest.approx((40.0 - 20.0) / 10.0 * 3600)
    assert m.time_to_empty_s is None


def test_linux_missing_root():
    assert read_linux_power_supplies("/nonexistent/path") == ([], [])


def test_derive_without_capacity():
    m = derive(BatteryRaw(status="Discharging", power_w=5.0))
    assert m.health_percent is None and m.time_to_empty_s is None


def test_windows_battery_parse():
    data = {
        "static": [{"DesignedCapacity": 50000, "ManufactureName": "SMP", "SerialNumber": "9", "DeviceName": "DELL"}],
        "full": [{"FullChargedCapacity": 45000}],
        "cycles": [{"CycleCount": 210}],
        "status": [{"Voltage": 12000, "RemainingCapacity": 30000, "Charging": False, "Discharging": True,
                    "DischargeRate": 8000, "ChargeRate": 0, "PowerOnline": False}],
        "win32": [{"Name": "DELL", "Chemistry": 6, "EstimatedChargeRemaining": 67, "DesignVoltage": 11400}],
    }
    b = parse_windows_batteries(data)[0]
    assert b.technology == "Lithium-ion" and b.cycle_count == 210 and b.percent == 67.0
    assert b.energy_design_wh == 50.0 and b.energy_full_wh == 45.0 and b.power_w == 8.0
    assert b.status == "Discharging" and b.external_power is False
    assert derive(b).health_percent == pytest.approx(90.0)
    assert parse_windows_batteries(None) == []
    assert parse_windows_batteries({"static": {"DesignedCapacity": 1000}})[0].energy_design_wh == 1.0


IOREG = '''
    | "CycleCount" = 143
    | "DesignCapacity" = 6000
    | "AppleRawMaxCapacity" = 5400
    | "AppleRawCurrentCapacity" = 2700
    | "Voltage" = 11000
    | "Amperage" = 18446744073709550616
    | "Temperature" = 3012
    | "IsCharging" = No
    | "ExternalConnected" = No
    | "FullyCharged" = No
    | "Serial" = "D123"
    | "DeviceName" = "bq40z651"
'''


def test_macos_battery_parse():
    b = parse_macos_battery(IOREG)[0]
    assert b.cycle_count == 143 and b.temperature_c == pytest.approx(30.12)
    assert b.power_w == pytest.approx(1.0 * 11.0)  # |-1000 mA| x 11 V
    assert derive(b).health_percent == pytest.approx(90.0)
    assert b.percent == pytest.approx(50.0) and b.status == "Discharging"
    assert parse_macos_battery("") == []
    assert to_signed64(2**64 - 1) == -1


def test_battery_section_no_battery():
    s = battery_section.build_section([], [], None, None, None)
    assert "No battery detected" in s.groups[0].rows[0].value


def test_battery_section_full(tmp_path):
    make_linux_battery(tmp_path)
    batteries, adapters = read_linux_power_supplies(str(tmp_path))
    s = battery_section.build_section(batteries, adapters, 80.0, False, 7200)
    text = s.to_text()
    assert "Health (full / design)" in text and "80.00 %" in text and "Cycle count" in text


def test_parsers():
    assert parse_meminfo("MemTotal: 2048 kB\nHugePages_Total: 4\n") == {"MemTotal": 2048 * 1024, "HugePages_Total": 4}
    route = "Iface\tDestination\tGateway\tFlags\nwlan0\t00000000\t0100A8C0\t0003\n"
    assert parse_proc_route(route) == [("wlan0", "192.168.0.1")]
    assert parse_resolv_conf("# c\nnameserver 1.1.1.1\nnameserver 1.1.1.1\nnameserver 9.9.9.9\n") == ["1.1.1.1", "9.9.9.9"]
    assert parse_os_release('PRETTY_NAME="Ubuntu 24.04 LTS"\nID=ubuntu\n')["PRETTY_NAME"] == "Ubuntu 24.04 LTS"
    assert parse_key_value("a: 1\nb : two\na: 3") == {"a": "1", "b": "two"}
    lspci = '00:02.0 "VGA compatible controller" "Intel Corporation" "UHD Graphics 620" -r07 "Dell" "0800"\n00:1f.3 "Audio device" "Intel" "x"'
    assert parse_lspci_mm(lspci)[0]["device"] == "UHD Graphics 620" and len(parse_lspci_mm(lspci)) == 1
    nv = "NVIDIA RTX, 550.1, 8192, 1024, 45, 12, 30.5, 1500, 7000, 4, 16"
    assert parse_nvidia_csv(nv)[0]["memory.total"] == "8192"
    lsblk = '{"blockdevices":[{"name":"sda","type":"disk","size":"500107862016"},{"name":"loop0","type":"loop"}]}'
    assert [d["name"] for d in parse_lsblk(lsblk)] == ["sda"] and parse_lsblk("garbage") == []


def test_dmidecode_memory():
    text = (
        "Handle 0x1\nMemory Device\n\tSize: 8 GB\n\tLocator: DIMM_A\n\tType: DDR4\n\tSpeed: 3200 MT/s\n\n"
        "Handle 0x2\nMemory Device\n\tSize: No Module Installed\n\tLocator: DIMM_B\n"
    )
    devices = parse_dmidecode_memory(text)
    assert len(devices) == 1 and devices[0]["Locator"] == "DIMM_A" and devices[0]["Type"] == "DDR4"


def test_secure_boot(tmp_path):
    path = tmp_path / "SecureBoot"
    path.write_bytes(b"\x06\x00\x00\x00\x01")
    assert secure_boot_state(str(path)) is True
    path.write_bytes(b"\x06\x00\x00\x00\x00")
    assert secure_boot_state(str(path)) is False
    assert secure_boot_state(str(tmp_path / "missing")) is None


def test_counter_rate():
    assert counter_rate(100, 600, 5) == 100.0
    assert counter_rate(600, 100, 5) == 0.0
    assert counter_rate(None, 1, 1) == 0.0
    assert counter_rate(1, 2, 0) == 0.0


def test_live_sampler_runs():
    sampler = LiveSampler()
    first = sampler.sample()
    second = sampler.sample()
    assert 0 <= second.cpu_percent <= 100 and second.mem_total > 0
    assert first.net_down_bps == 0.0 and second.disk_read_bps >= 0.0


def test_report_exports():
    sec = Section("x", "Example")
    g = sec.group("G")
    g.add("A", "1").add("B", None).add("C", "", show_na=True)
    assert [r.label for r in g.rows] == ["A", "C"] and g.rows[1].value == "Unavailable"
    sec.groups.append(Group("empty"))
    sec.prune()
    report = Report([sec])
    assert '"Example"' in report.to_json() and "[G]" in report.to_text() and "| A | 1 |" in report.to_markdown()


def test_collect_all_never_raises():
    report = collect_all()
    assert [s.key for s in report.sections] == section_keys()
    assert all(s.error is None for s in report.sections), [s.error for s in report.sections if s.error]
    with pytest.raises(KeyError):
        collect_section("nope")


def test_summary():
    from sysinfo_tool.core.summary import build_summary

    system = Section("system", "System")
    system.group("Operating system").add("Host name", "box").add("Distribution", "Ubuntu").add("Release", "6.8")
    cpu = Section("cpu", "CPU")
    cpu.group("Identity").add("Model", "Test CPU")
    cpu.group("Cores").add("Physical cores", 4).add("Logical processors", 8)
    lines = dict(build_summary({"system": system, "cpu": cpu}))
    assert lines["Host"] == "box" and lines["Processor"] == "Test CPU (4 cores, 8 threads)"
    assert "Ubuntu" in lines["Operating system"]
