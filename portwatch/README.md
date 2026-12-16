

# PortWatch

A minimal, read-only desktop monitor for the network sockets on your own machine.
It refreshes every two seconds, highlights new connections, and flags risky
services that are reachable from other hosts.

## Features

- Live table of TCP/UDP sockets with process name and PID
- Filters: All, Listening, Exposed, plus free-text search
- Red rows: a risky service (RDP, SMB, Telnet, Redis, databases...) bound to all interfaces
- Green rows: connections that appeared in the last few refreshes
- Rolling sparkline of the total socket count
- Export the current snapshot to CSV or JSON

## Run

```bash
pip install -r requirements.txt
python -m portwatch
```

Requires Python 3.10+. Process names for other users' sockets need elevated
privileges on Linux; on macOS, listing sockets at all requires running as root.

## Project layout

```
portwatch/
  core/engine.py     snapshots, risk flags, export (no Qt imports)
  ui/sparkline.py   QPainter line chart
  ui/widgets.py     frameless title bar
  ui/main_window.py  window and polling worker thread
tests/               engine tests and an offscreen UI smoke test
```

## Test

```bash
pip install pytest
QT_QPA_PLATFORM=offscreen python -m pytest tests/
```

## License

MIT
