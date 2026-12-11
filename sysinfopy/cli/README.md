# System Information

A desktop tool that collects detailed system, hardware and battery information and shows it live.
Built with PyQt6 on the pyqt6-desktop-scaffold-v2 kit (minimal dark UI, strict core/ui split).

## Run

    python run.py

That is all. `run.py` works from the project folder with no installation and no PYTHONPATH. If PyQt6 or psutil is
missing, it offers to install them. On Windows you can also double-click `run.bat`; on Linux and macOS use `./run.sh`.

Optional: `pip install .` installs a `sysinfo-tool` command.

## Command line

The same collectors are available without a GUI and without PyQt6 (only psutil is needed):

    python sysinfo_cli.py                          full report
    python sysinfo_cli.py -s battery cpu           selected sections (prefixes work: bat, sens)
    python sysinfo_cli.py --json -o report.json    JSON file (also: -f markdown)
    python sysinfo_cli.py find serial              search every collected value (exit code 1 = no match)
    python sysinfo_cli.py watch -i 2 -n 10         live metrics every 2 s, 10 samples (-f jsonl for scripts)
    python sysinfo_cli.py processes --sort mem --limit 10
    python sysinfo_cli.py connections --filter LISTEN
    python sysinfo_cli.py list                     available sections

Exit codes: 0 success, 1 a section failed or `find` matched nothing, 2 invalid usage, 130 interrupted.
Attached display details (resolution, refresh rate, DPI) come from Qt and are therefore GUI-only.
`pip install .` also installs the `sysinfo-cli` command.

## Pages

| Page | Content |
| --- | --- |
| Overview | Headline facts, live load, memory, swap, disk and network rates, battery, hottest sensor |
| System | OS, kernel/build, firmware mode, Secure Boot (Linux/Windows), board and BIOS, virtualization, uptime, sessions, Python runtime |
| CPU | Model, cores, caches, frequency and governor, counters, CPU time, load average, feature flags, hardware vulnerability mitigations (Linux), live per-core bars |
| Memory | RAM and swap with exact byte counts, kernel accounting (Linux), physical modules (slots, type, speed, part numbers) |
| Storage | Physical disks (model, serial, media, transport), volumes with usage and inodes, I/O counters |
| Graphics | GPU adapters (PCI, NVIDIA via nvidia-smi, AMD via sysfs, WMI on Windows, system_profiler on macOS), attached displays |
| Network | Interfaces, addresses, MAC, link speed, duplex, MTU, traffic counters, default gateway, DNS servers |
| Battery | Charge, state, design and full-charge capacity, health and wear, cycle count, voltage, power flow, temperature, charge thresholds, time estimates, AC adapters |
| Sensors | Temperature chips with limits, fans, thermal zones |
| Processes | Filterable, sortable process table (CPU, memory, threads, state, path) |
| Connections | TCP/UDP sockets with owning process |

Every information page can be copied as text. "Export report" writes JSON, plain text or Markdown.
"Screenshot" (or F12) saves the current page as a PNG. Scrolling pages are captured in full length, including the
part below the fold; the process and connection tables are captured as shown.

## Privacy

Only local sources are read. No packets are sent and no remote service is contacted. Reports contain serial numbers
and MAC addresses when the system exposes them; review an exported file before sharing it.

## Privileges

Most data needs no special rights. Some items do, and the tool says so on the page instead of guessing:
memory module details and DMI serial numbers on Linux (root), ACPI thermal zones on Windows (administrator),
the connection-to-process mapping on some systems.

## Battery health

Health is full-charge capacity divided by design capacity, computed from the values the battery reports.
Linux reads /sys/class/power_supply, Windows queries WMI (root/wmi battery classes), macOS parses ioreg AppleSmartBattery.
Time-to-empty and time-to-full are estimates from the instantaneous power flow.

## Tests

    pip install pytest pytest-qt
    QT_QPA_PLATFORM=offscreen python -m pytest

## Layout

    run.py / sysinfo_cli.py  launchers for the GUI and the CLI
    src/sysinfo_tool/cli.py  command-line interface
    src/sysinfo_tool/core/   pure Python (no Qt): collectors, parsers, report model, live sampler
    src/sysinfo_tool/ui/     kit modules plus views and main window
    tests/                   kit tests, core tests with fake sysfs/WMI/ioreg data, UI tests

## License

PyQt6 is GPLv3 or commercial, so a distributed build of this project must comply with the GPL.
License the project GPL-3.0-or-later, or port it to PySide6 (LGPL; see the scaffold's architecture notes).
