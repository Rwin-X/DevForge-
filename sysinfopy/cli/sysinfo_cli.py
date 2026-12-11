#!/usr/bin/env python3
"""Command-line System Information, runnable straight from the project folder.

    python sysinfo_cli.py            full report
    python sysinfo_cli.py --help     all commands and options

Only psutil is required (no Qt). No installation or PYTHONPATH setup is needed.
"""

import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def ensure_psutil() -> bool:
    if importlib.util.find_spec("psutil") is not None:
        return True
    print("The package 'psutil' is required.")
    if not sys.stdin or not sys.stdin.isatty():
        print(f"Install it with: {sys.executable} -m pip install psutil")
        return False
    if input("Install it now with pip? [y/N] ").strip().lower() != "y":
        return False
    if subprocess.run([sys.executable, "-m", "pip", "install", "psutil>=5.9"]).returncode != 0:
        print("Installation failed. Install psutil manually and run again.")
        return False
    return importlib.util.find_spec("psutil") is not None


if __name__ == "__main__":
    if sys.version_info < (3, 10):
        print("Python 3.10 or newer is required.")
        sys.exit(1)
    if not ensure_psutil():
        sys.exit(1)
    sys.path.insert(0, str(ROOT / "src"))
    from sysinfo_tool.cli import main

    sys.exit(main())
