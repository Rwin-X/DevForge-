
# SnipVault

A minimal desktop snippet manager. Everything is stored locally in a single
SQLite file, with fast full-text search across titles, tags and bodies.

## Features

- SQLite FTS5 search with prefix matching and ranking; falls back to LIKE if
  your SQLite build lacks FTS5. Search input is sanitized, so odd characters never break a query
- Autosave when you switch snippets, search, or close the window
- Tags are normalized (lowercase, de-duplicated)
- One-click copy to clipboard
- Import and export as JSON; imports skip exact duplicates
- Shortcuts: Ctrl+S save, Ctrl+N new, Ctrl+F search
- Standard library only (plus PyQt6 for the GUI)

## Run

```bash
pip install -r requirements.txt
python -m snipvault
```

Requires Python 3.10+. The database lives at `~/.snipvault/snippets.db`.

## Project layout

```
snipvault/
  core/store.py      storage, search, import/export (no Qt imports)
  ui/widgets.py      frameless title bar
  ui/main_window.py  window and autosave logic
tests/               store tests (FTS5 and fallback) and an offscreen UI smoke test
```

## Test

```bash
pip install pytest
QT_QPA_PLATFORM=offscreen python -m pytest tests/
```

## License

MIT
