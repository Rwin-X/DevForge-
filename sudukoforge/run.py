#!/usr/bin/env python3
"""Direct launcher: `python run.py` starts Sudoku Forge without installing anything.

    python run.py            start the application
    python run.py --check    run a quick self-test of the solver and generator (no window)
"""

from __future__ import annotations

import multiprocessing
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))  # also applies in the worker processes that Qt jobs spawn


def self_check() -> int:
    """Exercise the core engine without needing PyQt6."""
    from sudokuforge.core.analysis import analyze
    from sudokuforge.core.generator import generate
    from sudokuforge.core.puzzle import Puzzle

    cases = [
        ("standard", 9, "classic", "medium"),
        ("standard", 9, "killer", "medium"),
        ("jigsaw", 6, "thermo", "easy"),
        ("samurai", 9, "classic", "easy"),
    ]
    failed = 0
    for kind, size, variant, difficulty in cases:
        spec = {"kind": kind, "size": size, "variant": variant, "difficulty": difficulty, "seed": 1, "time_limit": 60}
        result = generate(spec)
        report = analyze(Puzzle.from_dict(result["puzzle"]), 30)
        ok = report["state"] == "unique" and report["solution"] == result["solution"]
        failed += not ok
        print(f"{kind:8} {size:2} {variant:8} -> {result['rating']['label']:8} {'ok' if ok else 'FAILED'}")
    print("Self-check passed." if not failed else f"Self-check failed in {failed} case(s).")
    return 1 if failed else 0


def main() -> int:
    if "--check" in sys.argv[1:]:
        return self_check()
    try:
        import PyQt6  # noqa: F401
    except ImportError:
        print("PyQt6 is required. Install it with:  pip install PyQt6", file=sys.stderr)
        return 1
    from sudokuforge.app import main as run_app

    return run_app()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
