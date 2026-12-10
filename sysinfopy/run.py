#!/usr/bin/env python3
"""Start System Information directly from the project folder.

    python run.py

No installation or PYTHONPATH setup is needed. If a dependency is missing,
the script offers to install it for the current Python interpreter.
"""

import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REQUIRED = {"PyQt6": "PyQt6>=6.5", "psutil": "psutil>=5.9"}


def missing_packages() -> list[str]:
    return [spec for module, spec in REQUIRED.items() if importlib.util.find_spec(module) is None]


def ensure_dependencies() -> bool:
    missing = missing_packages()
    if not missing:
        return True
    print("Missing required packages: " + ", ".join(missing))
    if not sys.stdin or not sys.stdin.isatty():
        print(f"Install them with: {sys.executable} -m pip install " + " ".join(f'"{m}"' for m in missing))
        return False
    answer = input("Install them now with pip? [y/N] ").strip().lower()
    if answer != "y":
        return False
    result = subprocess.run([sys.executable, "-m", "pip", "install", *missing])
    if result.returncode != 0:
        print("Installation failed. Install the packages manually and run again.")
        return False
    return not missing_packages()


def main() -> int:
    if sys.version_info < (3, 10):
        print("Python 3.10 or newer is required.")
        return 1
    if not ensure_dependencies():
        return 1
    sys.path.insert(0, str(ROOT / "src"))
    from sysinfo_tool.app import main as run_app

    return run_app()


if __name__ == "__main__":
    sys.exit(main())
