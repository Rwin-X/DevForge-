[Uploading CONTRIBUTING.md…]()
# Contributing

Small project, simple rules.

## Setup

```bash
git clone https://github.com/<your-username>/clipvault.git
cd clipvault
pip install -e ".[dev]"
```

## Project layout

- `src/clipvault/core/` — plain Python (clipboard history model,
  persistence, content classification). No Qt imports. Covered by
  `tests/test_history.py` and `tests/test_classify.py`.
- `src/clipvault/ui/` — PyQt6 widgets, the main window, and the clipboard
  polling loop. Covered by `tests/test_main_window.py` (pytest-qt).

## Running tests

```bash
QT_QPA_PLATFORM=offscreen pytest -v
```

## Guidelines

- Keep `core/` free of Qt imports so it stays testable without a display.
- `QSettings` is real, persistent, on-disk state shared by every
  `MainWindow` instance that doesn't pass an explicit `path` — it is
  **not** reset between tests the way a plain Python object would be.
  `MainWindow` takes its settings location from the module-level
  `_SETTINGS_PATH` constant specifically so tests can monkeypatch it
  to a `tmp_path` file (see `isolated_history` in
  `tests/test_main_window.py`). If you add a new piece of persisted
  state, make sure it goes through `self._settings`, not a second
  ad hoc `QSettings(...)` call, or it'll bypass this isolation and can
  leak between tests (or between runs of the real app in confusing ways).
- The system clipboard (`QGuiApplication.clipboard()`) is likewise one
  process-wide singleton. Tests reset it in the `isolated_clipboard`
  fixture; don't assume it starts empty in a new test.
- When removing widgets from a layout for rebuild (e.g. in
  `_clear_rows`), always go through `_retire_widget()` rather than a bare
  `deleteLater()`. `deleteLater()` only *schedules* destruction — Qt can
  still dispatch a paint/resize event to the widget (or to a grandchild
  buried in its layout, e.g. an `IconButton` inside an `EntryRow`) before
  that deferred delete actually runs. When that happens, PyQt6 raises
  `RuntimeError: wrapped C/C++ object has been deleted` from inside Qt's
  own event dispatch, which is severe enough to segfault the interpreter
  rather than just fail the one operation. `_retire_widget()` calls
  `setUpdatesEnabled(False)` on the widget and every descendant (blocking
  further paint events at the Qt level), then `hide()` and
  `setParent(None)` to detach it immediately, before scheduling deletion.
  This bug is rare and timing-dependent (it showed up roughly 1 run in 50
  in local testing, and only with widgets nested a couple of layers
  deep) — if you're adding another place that recreates widget
  subtrees on refresh, route removal through this helper rather than
  reintroducing a bare `deleteLater()`.
- Look and spacing come from `ui/theme.py` only — no hard-coded colors
  elsewhere.
- Open an issue before a large change so we can agree on scope first.
