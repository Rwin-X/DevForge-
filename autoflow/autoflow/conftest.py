import sys
from PyQt6.QtWidgets import QApplication
from .core import engine
from .ui import workers
from .ui.main_window import MainWindow
from .ui.theme import apply_theme

def run_once():
    """Apply the saved rules without a window (cron, Task Scheduler)."""
    try:
        log = engine.execute(*engine.load_config(), settle=5)
    except ValueError as exc:
        sys.exit(f"ERROR {exc}")
    print("\n".join(log) or "Nothing to do")
    sys.exit(any(line.startswith("FAIL") for line in log))

def main():
    if "--once" in sys.argv:
        run_once()
    app = QApplication(sys.argv)
    apply_theme(app)
    workers.install(app)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
