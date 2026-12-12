[README.md](https://github.com/user-attachments/files/36264330/README.md)# FileSentry

A small file integrity monitor: SHA-256 baseline, live watching plus periodic full rescans, alerts.

## Run
Requires Python 3.10+.

- Windows: double-click `run.bat`
- Linux / macOS: `sh run.sh`

Both create a local `.venv`, install PyQt6 (internet needed the first time) and start the app.
If PyQt6 is already installed: `python -m filesentry`, or run the single file `FileSentry.pyz`.

Add files or folders, build the baseline, press Start.

Data is stored in `~/.filesentry` (config, baseline, `events.jsonl`).

## Screenshots
Rendered offscreen with demo files.

### Monitor, light theme
![Monitor, light theme](docs/screenshots/monitor-light.png)

### Alerts, light theme
![Alerts, light theme](docs/screenshots/alerts-light.png)

### Monitor, dark theme
![Monitor, dark theme](docs/screenshots/monitor-dark.png)

### Alerts, dark theme
![Alerts, dark theme](docs/screenshots/alerts-dark.png)

## Limits
- The baseline is not signed. Anyone who can write to `~/.filesentry` can forge it. Record the Baseline ID elsewhere.
- It does not report which process or user made a change (use auditd or Sysmon for that).
- A change made and reverted between two scans can be missed.
- It only monitors while the application is running.

PyQt6 is GPLv3 or commercial; distribute this project under GPL-3.0 or port it to PySide6.
