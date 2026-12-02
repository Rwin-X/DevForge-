"""Application entry point."""

from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtWidgets import QApplication

from .ui import workers
from .ui.main_window import APP_NAME, MainWindow
from .ui.theme import apply_theme


def main(argv: list[str] | None = None) -> int:
    args = sys.argv if argv is None else argv
    app = QApplication(args)
    app.setApplicationName(APP_NAME)
    apply_theme(app)
    workers.install(app)

    window = MainWindow()
    if len(args) > 1:
        window.open_paths([Path(a) for a in args[1:]])
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
