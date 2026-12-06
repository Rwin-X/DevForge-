"""Entry point: python -m minimal_player [files or folders ...]"""
from __future__ import annotations

import sys

from PyQt6.QtWidgets import QApplication

from .ui import theme, workers
from .ui.main_window import MainWindow


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    app = QApplication(args)
    app.setApplicationName("minimal_player")
    theme.apply_theme(app)
    workers.install(app)

    window = MainWindow()
    window.show()
    if len(args) > 1:
        window.load_paths(args[1:])
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
