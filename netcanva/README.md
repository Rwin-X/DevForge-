# NetCanvas

Draw networks as freely as in a paint program, then configure, simulate and analyze them.
NetCanvas is an educational simulator: it never sends packets and never scans a real network.

![Design view](docs/design.png)

## Run
Requires Python 3.10 or newer.

Quickest way, without installing NetCanvas itself:

    pip install -r requirements.txt
    python run.py

Or install it as a command:

    python -m venv .venv
    . .venv/bin/activate          # Windows: .venv\Scripts\activate
    pip install .
    netcanvas

For development: `pip install -e ".[test]"`, then `python -m pytest`.

## Standalone executable
No Python is needed to run the result. Build on the operating system you want to target.

- **Windows:** double-click `build_windows.bat`; the result is `dist\\netcanvas.exe`.
- **Linux, macOS:** `pip install . pyinstaller && python build.py`; the result is in `dist/`.

## First steps
1. File > New from template > Small office.
2. Open Simulate, choose PC1 as the source and Server1 as the target, press Run, then Play.
3. Open Analyze and press Run analysis. Select a finding to see it on the canvas.
4. Open Learn, pick Level 0, press Load topology, solve the task and press Check.

## Features
- **Design:** 13 device types, 5 cable types, drawing tools, layers, zones, group, lock, align, minimap, rulers.
- **Configure:** IPv4 and IPv6, VLANs and trunks, STP, static routes, OSPF, NAT, ACLs, DHCP, DNS, HTTP.
- **Simulate:** ping, traceroute, DNS, DHCP and HTTP step by step, headers per hop, live tables, console.
- **Analyze:** addressing, layer 1 to 3, design and security findings, statistics, reachability, calculators.
- **Learn:** 11 levels, 5 troubleshooting challenges, hints, saved progress, glossary.
- **Files:** versioned JSON projects, autosave and recovery, PNG, SVG, PDF, HTML report, CSV.

Keyboard shortcuts: press F1. Protocol simplifications: Help > Simulation simplifications.

## Adding lessons
Add a JSON list to `src/netcanvas/data/lessons/`. Each entry needs `id`, `title`, `text`, `task`,
`network` and `checks`; see `track.json`. Check types: `ping`, `traceroute`, `dns`, `dhcp`, `http`,
`link`, `field`, `device`, `no_finding`.

## License
GPL-3.0-only, because PyQt6 is GPL. Add the full license text as `LICENSE` before publishing.
