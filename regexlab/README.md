# RegexLab

A minimal desktop regex tester with live highlighting, group inspection and a
replacement preview. Patterns are evaluated in a separate process with a timeout,
so a catastrophic-backtracking pattern (ReDoS) cannot freeze the application.

## Features

- Live match highlighting in the test text, alternating shades for adjacent matches
- Match list with span and every capture group (named groups show their name)
- Flag toggles: i, m, s, x, a
- Replacement preview using `\1`, `\g<name>` and friends (an empty replacement deletes matches)
- Timeout protection: the worker process is killed after 2 seconds and restarted on demand
- Stale requests are skipped, so fast typing never queues up slow work

## Run

```bash
pip install -r requirements.txt
python -m regexlab
```

Requires Python 3.10+. Uses Python's `re` dialect.

## Project layout

```
regexlab/
  core/engine.py     evaluate() and SafeMatcher (no Qt imports)
  ui/widgets.py      frameless title bar
  ui/main_window.py  window, debounce, worker thread, highlighting
tests/               engine tests (including a ReDoS timeout) and a UI smoke test
```

## Test

```bash
pip install pytest
QT_QPA_PLATFORM=offscreen python -m pytest tests/
```

## License

MIT
