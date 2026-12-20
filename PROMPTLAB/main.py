"""Run PROMPTLAB from a source checkout: python main.py"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from promptlab.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
