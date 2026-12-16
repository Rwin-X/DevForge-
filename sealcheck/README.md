# SealCheck

A minimal desktop file integrity checker. Record a SHA-256 baseline of a folder,
then verify it later to see exactly which files were modified, added or removed.

## Features

- Parallel hashing on a worker thread, cancellable at any time
- Optional passphrase: the baseline is authenticated with HMAC-SHA256 using a
  scrypt-derived key, so editing the baseline file itself is detected
- Rejects stripped authentication, wrong passphrases and malformed baselines
- Export the verification result as a text report
- Standard library only (plus PyQt6 for the GUI)

## Run

```bash
pip install -r requirements.txt
python -m sealcheck
```

Requires Python 3.10+.

## Use

1. Pick a folder and press **Create baseline**; choose where to save the JSON file.
2. Later, press **Verify against baseline** and open that file.
3. Without a passphrase the baseline detects file changes but not edits to the
   baseline itself. Keep it somewhere the monitored data cannot reach, or use a passphrase.

## Project layout

```
sealcheck/
  core/engine.py     scanning, baselines, authentication, comparison (no Qt imports)
  ui/widgets.py      frameless title bar
  ui/main_window.py  window and job worker thread
tests/               engine tests and an offscreen UI smoke test
```

## Test

```bash
pip install pytest
QT_QPA_PLATFORM=offscreen python -m pytest tests/
```

## License

MIT
