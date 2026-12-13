"""Convenience launcher: python run.py [--demo] [--data-dir PATH]"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from cortex.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
