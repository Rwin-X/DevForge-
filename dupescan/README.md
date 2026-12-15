

# DupeScan

A minimal desktop duplicate file finder built with PyQt6. Scans a folder, groups
identical files, and lets you delete the extra copies.

## How it works

Files are narrowed down in three stages, so most files are never fully read:

1. Group by file size.
2. Group by a hash of the first 64 KB.
3. Group by a hash of the full content (BLAKE2b).

Hardlinks to the same data and symlinks are ignored. Scanning runs on a worker
thread and can be cancelled at any time.

## Run

```bash
pip install -r requirements.txt
python -m dupescan
```

Requires Python 3.10+.

## Use

- Pick a folder and press **Scan** (or Enter in the path field).
- Select files inside a group and press **Delete selected**.
- Double-click a file to open its folder.
- At least one copy per group is always kept. Deletion is permanent.

## Project layout

```
dupescan/
  core/engine.py     scan pipeline and deletion, no Qt imports
  ui/style.py        palette and stylesheet
  ui/widgets.py      frameless title bar and window controls
  ui/main_window.py  window and scan worker thread
tests/               engine tests and an offscreen UI smoke test
```

## Test

```bash
pip install pytest
QT_QPA_PLATFORM=offscreen python -m pytest tests/
```

## License

MIT
