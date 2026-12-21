[Uploading README.md…]()
# ClipVault

A small, dark, frameless desktop clipboard history manager built with PyQt6.

It watches your clipboard in the background and keeps a scrollable history
of everything you copy. Pin the things you reuse often (an SSH key, a SQL
snippet, a boilerplate reply) so they never get pushed out, give them a
short label, and search across everything else.

![ClipVault screenshot](docs/screenshot.png)

## Features

- Automatic clipboard history, newest first
- Pin important entries so they're never auto-trimmed; give them a label
- Instant search across both content and labels
- One-click copy back to the clipboard, or delete an entry
- Pause/resume monitoring whenever you're copying something you don't
  want tracked
- History persists between runs (`~/.clipvault/history.json`), autosaved
  periodically and on close
- Per-entry content hints (URL, email, path, code, plain text) shown as a
  small glyph

## Install

Requires Python 3.10+.

```bash
git clone https://github.com/<your-username>/clipvault.git
cd clipvault
pip install -e .
clipvault
```

Or run it straight from source without installing:

```bash
pip install PyQt6
PYTHONPATH=src python -m clipvault.app
```

## Download a prebuilt binary

Prebuilt binaries for Linux, Windows, and macOS are attached to each
[release](https://github.com/<your-username>/clipvault/releases), built by
`.github/workflows/build.yml`. They bundle the full Qt runtime (roughly
100-150 MB) and need nothing else installed.

## Development

```bash
pip install -e ".[dev]"
QT_QPA_PLATFORM=offscreen pytest
```

- `src/clipvault/core/` — plain Python: the history model, persistence,
  and content classification. No Qt dependency.
- `src/clipvault/ui/` — PyQt6 widgets, the main window, and the clipboard
  polling loop.

## How it works

ClipVault polls `QClipboard` on a short timer (twice a second) rather than
relying solely on Qt's `dataChanged` signal, which behaves inconsistently
across platforms and window managers. Only plain text is tracked; copied
images or files are ignored. The most recent 200 unpinned entries are kept
by default — pinned entries are never auto-trimmed.

## License

PyQt6 is GPLv3 (or a commercial Riverbank license). This project is
distributed under **GPL-3.0-only** to comply with that — see
[LICENSE](LICENSE).
