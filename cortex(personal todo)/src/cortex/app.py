"""Application entry point."""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

from PyQt6.QtWidgets import QApplication

from . import APP_NAME
from .core.seed import seed_demo, seed_welcome
from .core.storage import Storage
from .ui import workers
from .ui.context import Context
from .ui.main_window import MainWindow
from .ui.settings import Settings
from .ui.theme import apply_theme


def data_dir() -> Path:
    return Path(os.environ.get("CORTEX_HOME") or Path.home() / ".cortex")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cortex", description="Dashboard, planner and second brain")
    parser.add_argument("--demo", action="store_true", help="start with rich sample data in a throwaway database")
    parser.add_argument("--data-dir", help="folder for the database and settings (default: ~/.cortex)")
    args, qt_args = parser.parse_known_args(argv if argv is not None else sys.argv[1:])

    app = QApplication([sys.argv[0], *qt_args])
    app.setApplicationName(APP_NAME)
    apply_theme(app)
    workers.install(app)

    folder = Path(tempfile.mkdtemp(prefix="cortex-demo-")) if args.demo else Path(args.data_dir) if args.data_dir else data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    db_path = folder / "cortex.db"
    storage = Storage(db_path)
    ctx = Context(storage, Settings("cortex", path=folder / "settings.ini"))
    if args.demo:
        seed_demo(storage, ctx.today())
    elif ctx.settings.get("app/seeded", False, bool) is False and not storage.list_notes(limit=1) and not storage.list_tasks():
        seed_welcome(storage, ctx.today())
    ctx.settings.set("app/seeded", True)

    window = MainWindow(ctx, str(db_path))
    ctx.settings.restore_geometry(window)
    window.show()
    code = app.exec()
    storage.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
