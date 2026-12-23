"""Pytest setup: offscreen Qt platform and project root on sys.path. Needs pytest-qt."""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # must happen before QApplication exists
ROOT = Path(__file__).resolve().parents[1]
for candidate in (ROOT / "src", ROOT):  # src layout first, then flat layout
    if candidate.is_dir():
        sys.path.insert(0, str(candidate))
