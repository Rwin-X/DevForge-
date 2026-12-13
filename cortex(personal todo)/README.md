# Cortex

Dashboard, weekly planner and linked-notes second brain in one local PyQt6 app.
Everything is stored in a single SQLite file (`~/.cortex/cortex.db`, override with `CORTEX_HOME` or `--data-dir`).

## Run

    pip install -r requirements.txt
    python run.py            # your data
    python run.py --demo     # throwaway database full of sample data

## Quick capture (dashboard)

    Write report !high #work @Atlas ^fri ~1h30m

`!high|med|low|1-3` priority, `#tag`, `@project` (use `_` for spaces), `^today|tomorrow|mon..sun|+3d|+2w|2026-12-25`, `~30m|1h|1h30m`.

## Shortcuts

Ctrl+K search/commands, Ctrl+N new task, Ctrl+Shift+N new note, Ctrl+D daily note, Ctrl+1..6 switch views,
Ctrl+L insert note link, Ctrl+click follow `[[link]]`.

## Layout

    src/cortex/core   pure Python (no Qt): models, parsing, planner scoring, SQLite storage + FTS5, graph layout
    src/cortex/ui     PyQt6 views; theme.py is the only place colors and QSS live
    tests             python -m pytest   (QT_QPA_PLATFORM=offscreen for headless)
