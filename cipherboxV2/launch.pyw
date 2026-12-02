"""Starts CipherBox from a source checkout without installing it.

Used by the right-click menu entries and by double-clicking on Windows (.pyw files run
without a console window). Arguments are passed on to the program.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from cipherbox.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
