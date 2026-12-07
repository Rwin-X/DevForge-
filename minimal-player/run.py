#!/usr/bin/env python3
"""Run the player directly:  python run.py [files or folders ...]

Works from any working directory. On Windows, double-click run.pyw to start
without a console window.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from minimal_player.main import main
except ModuleNotFoundError as exc:
    if exc.name and exc.name.split(".")[0] == "PyQt6":
        sys.exit("PyQt6 is not installed. Run:  pip install PyQt6")
    raise

if __name__ == "__main__":
    raise SystemExit(main())
