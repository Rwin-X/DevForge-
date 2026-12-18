"""Bundled example projects (JSON files in comfar_lite/examples)."""
from __future__ import annotations

import json
from pathlib import Path

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"


def list_examples() -> list:
    """[(project name, path)] sorted by file name (01_..., 02_...)."""
    out = []
    for path in sorted(EXAMPLES_DIR.glob("*.json")):
        try:
            name = json.loads(path.read_text(encoding="utf-8"))["project"]["name"]
        except (OSError, ValueError, KeyError):
            continue
        out.append((name, path))
    return out
