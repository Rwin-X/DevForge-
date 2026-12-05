"""Render documentation screenshots of the app in several states (offscreen)."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtCore import QCoreApplication, QElapsedTimer
from PyQt6.QtWidgets import QApplication

from matrixlab.ui import theme, workers
from matrixlab.ui.main_window import MainWindow
from matrixlab.ui.settings import Settings

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "screenshots")


def settle(app: QApplication, window: MainWindow, timeout_ms: int = 5000) -> None:
    clock = QElapsedTimer()
    clock.start()
    app.processEvents()
    while clock.elapsed() < timeout_ms:
        QCoreApplication.processEvents()
        if window.is_idle():
            break
    for _ in range(5):
        app.processEvents()


def select(window: MainWindow, category: str, op_key: str) -> None:
    window._last_op_by_category[category] = op_key
    window._select_category(category, compute=False)
    window.compute()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    theme.apply_theme(app)
    workers.install(app)
    tmp = tempfile.mkdtemp()
    window = MainWindow(Settings("matrixlab-shots", path=os.path.join(tmp, "s.ini")))
    window.resize(1180, 740)
    window.show()

    def shot(name: str) -> None:
        settle(app, window)
        window.grab().save(str(OUT / f"{name}.png"))
        print("saved", name)

    A = [["2", "1", "1"], ["4", "3", "3"], ["8", "7", "9"]]
    window.editor_a.set_rows(A, notify=False)
    window.editor_b.set_rows([["1", "0", "2"], ["0", "1", "3"], ["1", "1", "1"]], notify=False)

    select(window, "Arithmetic", "mul")
    shot("01-multiply")

    select(window, "Properties", "overview")
    shot("02-overview")

    window.editor_b.set_rows([["1"], ["2"], ["3"]], notify=False)
    select(window, "Systems", "solve")
    shot("03-solve")

    select(window, "Systems", "inverse")
    shot("04-inverse")

    select(window, "Decompositions", "rref")
    shot("05-rref-steps")

    window.editor_a.set_rows([["4", "1", "2"], ["1", "3", "0"], ["2", "0", "5"]], notify=False)
    select(window, "Decompositions", "svd")
    shot("06-svd")

    select(window, "Spectral", "eigen")
    window._decimal.setChecked(True)
    shot("07-eigen-decimal")

    window.editor_a.set_rows([["0", "-1"], ["1", "0"]], notify=False)
    select(window, "Spectral", "eigen")
    shot("08-complex-eigen")

    window.editor_a.set_rows([["1", "2"], ["2", "4"]], notify=False)
    select(window, "Systems", "inverse")
    shot("09-error-singular")
    window.close()


if __name__ == "__main__":
    main()
