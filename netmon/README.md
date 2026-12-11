# Network Connections Monitor

A minimal, dark, frameless desktop app that shows your system's live TCP/UDP
connections in one table: local/remote address, status, owning process and
PID. Built with PyQt6.

## Install

```bash
pip install PyQt6 psutil
```

## Run

```bash
cd netmon
PYTHONPATH=src python -m netmon.main
```

## What it does

- Polls the OS every 1.5s (via `psutil.net_connections`) and refreshes the
  table without blocking the UI (the poll runs on a background task).
- Stat tiles: total connections, TCP count, UDP count, listening sockets,
  established sockets.
- Free-text search across address, port, status and process name.
- Protocol filter: All / TCP / UDP.
- Window size and position are remembered between runs.

## Architecture

- `core/` — plain Python, no Qt. `connection.py` is the row data model;
  `monitor.py` fetches and summarizes connections via `psutil`. Fully unit
  tested without a display.
- `ui/` — the PyQt6 shell (installed from the `pyqt6-desktop-scaffold-v2`
  kit) plus `main_window.py`, the one view this app has.
- Polling goes through `run_task`, so a slow syscall (seen under heavy
  connection counts) never freezes the window; a poll in flight is skipped
  rather than queued twice.

## Known limitations (tested honestly, not guessed)

- **Permissions**: on most systems, resolving the PID and process name for
  connections owned by other users requires elevated privileges. Without
  them, `psutil` reports those rows with no PID — shown here as `-` rather
  than being hidden, so the total count still matches what the OS reports.
  Run as root/Administrator to see full ownership.
- **Windows**: not run or verified on a real Windows box in this session —
  only the cross-platform `psutil` calls, which are documented to work
  there. The permission caveat above is typically more restrictive on
  Windows than Linux.
- **macOS / Wayland window chrome**: the frameless shell's native move/resize
  is verified in the kit on Linux/offscreen; real macOS traffic-light
  buttons and Wayland-specific window behavior are not drawn/verified here.
- **IPv6 and UDP "status"**: UDP sockets have no connection state, so their
  status column shows `-`; this is correct, not a bug.
- **Very high connection counts** (10k+, e.g. a busy server): the table uses
  the kit's Model/View table, which scales better than `QTableWidget`, but
  this hasn't been load-tested at that scale here.

## Tests

```bash
QT_QPA_PLATFORM=offscreen PYTHONPATH=src python -m pytest tests/ -v
```

37 tests pass offscreen (9 core logic, 23 kit, 5 main-window).
