"""Launcher used for the standalone build (PyInstaller cannot run `python -m`)."""
import sys

from lanhub.app import main

if __name__ == "__main__":
    sys.exit(main())
