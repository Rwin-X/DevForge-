"""Application entry point."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .core.config import APP_NAME, default_data_dir, resolve_paths
from .core.context import build_context
from .core.redaction import configure_logging

log = logging.getLogger("promptlab.app")


def load_bundled_fonts(root: Path) -> int:
    """Register any .ttf/.otf files in assets/fonts (for example JetBrains Mono and Inter)."""
    from PyQt6.QtGui import QFontDatabase

    count = 0
    for path in sorted(root.glob("*")):
        if path.suffix.lower() in (".ttf", ".otf") and QFontDatabase.addApplicationFont(str(path)) >= 0:
            count += 1
    return count


def fonts_dir() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    return base / "assets" / "fonts"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="promptlab", description="PROMPTLAB prompt engineering studio")
    parser.add_argument("--data-dir", type=Path, help="Folder for the database, logs and backups")
    parser.add_argument("--db", type=Path, help="Database file (overrides the saved location)")
    parser.add_argument("--smoke-test", action="store_true", help="Start, render the main window, then exit (for CI and packaging checks)")
    return parser.parse_args(argv)


def _load_dotenv() -> None:
    """Optional: read PROMPTLAB_* variables from a .env file when python-dotenv is installed."""
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(Path.cwd() / ".env", override=False)


def main(argv: list[str] | None = None) -> int:
    _load_dotenv()
    args = parse_args(argv)
    from PyQt6.QtWidgets import QApplication

    from .ui import theme
    from .ui.main_window import MainWindow
    from .ui.settings import Settings

    data_dir = (args.data_dir or default_data_dir()).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    ui_settings = Settings(APP_NAME, path=data_dir / "ui.ini")
    saved_db = ui_settings.get("db_path", "") or None
    paths = resolve_paths(args.db or saved_db, data_dir)
    ctx = build_context(paths)
    configure_logging(paths.log_dir, str(ctx.settings.get("log_level", "INFO")))
    log.info("Starting PROMPTLAB with database %s", paths.db_path)

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("devforge")
    load_bundled_fonts(fonts_dir())
    theme.set_accent(str(ctx.settings.get("accent", theme.ACCENT)))
    theme.apply_theme(app)

    window = MainWindow(ctx, ui_settings)

    def excepthook(exc_type, exc, tb) -> None:  # noqa: ANN001
        log.error("Unhandled exception", exc_info=(exc_type, exc, tb))
        try:
            from .ui.widgets import Toast
            Toast.show_message(window, f"Unexpected error: {exc_type.__name__}. Details were written to the log.", kind="error", ms=6000)
        except Exception:
            pass

    sys.excepthook = excepthook
    ui_settings.restore_geometry(window)
    window.show()
    if args.smoke_test:
        from PyQt6.QtCore import QTimer

        QTimer.singleShot(1500, app.quit)
    code = app.exec()
    ctx.close()
    return code
