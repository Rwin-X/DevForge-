"""Build a standalone PROMPTLAB application with PyInstaller.

Usage: python scripts/build_executable.py [--onefile]

The result is written to dist/PROMPTLAB. Build on the operating system you are targeting;
PyInstaller does not cross-compile.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--onefile", action="store_true", help="Single executable instead of a folder (slower start)")
    args = parser.parse_args()
    try:
        import PyInstaller.__main__ as pyi
    except ImportError:
        print("PyInstaller is not installed. Run: pip install pyinstaller", file=sys.stderr)
        return 1

    sep = os.pathsep
    options = [
        str(ROOT / "main.py"),
        "--name", "PROMPTLAB",
        "--noconfirm", "--clean",
        "--windowed",
        "--paths", str(ROOT / "src"),
        "--add-data", f"{ROOT / 'src' / 'promptlab' / 'migrations'}{sep}promptlab/migrations",
        "--add-data", f"{ROOT / 'assets'}{sep}assets",
        "--collect-submodules", "keyring.backends",
        "--collect-submodules", "alembic",
        "--hidden-import", "sqlalchemy.dialects.sqlite",
        "--exclude-module", "tkinter",
        "--onefile" if args.onefile else "--onedir",
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build"),
        "--specpath", str(ROOT / "build"),
    ]
    pyi.run(options)
    print(f"\nBuilt: {ROOT / 'dist' / 'PROMPTLAB'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
