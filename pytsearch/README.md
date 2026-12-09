# Text Search

A minimal desktop GUI for searching large plain-text files quickly, with
flexible match options and result sorting.

![Empty state](screenshots/empty-state.png)
![Search results](screenshots/search-results.png)

## Features

- Open any text file (`.txt`, `.log`, `.md`, `.csv`, or any other plain text)
- Search as you type, run off the UI thread so the window never freezes
- Match modes: case sensitive, whole word, regular expression
- Sort results by line number, line length, match count, or alphabetically,
  ascending or descending
- Shows matching line count and search time

## Requirements

- Python 3.10+
- PyQt6

## Run from source

```bash
pip install PyQt6
python -m textsearch
```

## Run the prebuilt executable (Linux)

`dist/TextSearch` is a standalone Linux binary built with PyInstaller — no
Python install needed. Just run it:

```bash
./dist/TextSearch
```

It needs an X11 or Wayland desktop session, plus `libxcb-cursor0` (the Qt
XCB platform plugin's dependency). On Debian/Ubuntu:

```bash
sudo apt install libxcb-cursor0
```

If you're on Windows or macOS, or want a smaller binary, build your own with
PyInstaller instead of using the bundled one:

```bash
pip install PyQt6 pyinstaller
pyinstaller --noconfirm --onefile --windowed --name TextSearch run.py
```

## License

This project uses PyQt6, which is licensed under the GPLv3 (or a commercial
PyQt license from Riverbank Computing). If you plan to distribute this
application, it must comply with the GPL, or you should port it to PySide6
(LGPL) instead. This note is a factual flag, not legal advice.

## Development

```bash
pip install PyQt6 pytest pytest-qt
QT_QPA_PLATFORM=offscreen python -m pytest
```

`textsearch/core/` holds the plain-Python search engine (no Qt import,
testable standalone). `textsearch/ui/` holds the PyQt6 interface.
