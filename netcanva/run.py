#!/usr/bin/env python3
"""Start NetCanvas straight from the source folder: python run.py"""
import sys
from pathlib import Path


def main() -> int:
    if sys.version_info < (3, 10):
        print("NetCanvas needs Python 3.10 or newer.")
        return 1
    sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
    try:
        import PyQt6.QtWidgets  # noqa: F401 - checked here to give a clear message
    except ImportError as error:
        print(f"PyQt6 could not be loaded: {error}")
        print(f'Install it with: "{sys.executable}" -m pip install -r requirements.txt')
        return 1
    from netcanvas.main import main as start
    return start()


if __name__ == "__main__":
    sys.exit(main())
