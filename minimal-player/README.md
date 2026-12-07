# Minimal Player

A very small desktop music player. PyQt6, no extra dependencies.

## Run

    pip install -r requirements.txt
    python run.py                  # empty window, drop files or open a folder
    python run.py ~/Music/Album    # or pass files / folders

On Windows, double-click `run.pyw` (no console window). On Linux/macOS: `./run.py`.
`python -m minimal_player` also still works.

## Controls

| Action | Input |
|---|---|
| Play / pause | Space |
| Seek 5 s | Left / Right |
| Volume | Up / Down, or the slider |
| Next / previous | N / P, or the buttons (previous restarts the track after 3 s) |
| Play a track | Double-click it in the list |
| Load music | Folder button, file button, or drag and drop |
| Change theme | T / Shift+T, or the dot button next to the file button |

Formats: mp3, flac, wav, ogg, opus, m4a, aac, wma (whatever your OS codecs support).
Volume, last folder and theme are remembered.

## Themes

Five dark palettes, one accent each: `mint` (default), `phosphor`, `mono`, `grid`, `ember`.
`phosphor` and `grid` also switch the UI font to monospace.
To add one, add an entry to `THEMES` in `minimal_player/ui/theme.py`; nothing else changes.

## Layout

    minimal_player/core/   pure Python, no Qt: library scan, play queue, time format
    minimal_player/ui/     theme, frameless window, widgets, workers (from the scaffold kit)
    tests/                 QT_QPA_PLATFORM=offscreen python -m pytest

## License note

PyQt6 is GPLv3 or commercial. If you distribute this app, license it GPL-3.0,
or port it to PySide6 (LGPL).
