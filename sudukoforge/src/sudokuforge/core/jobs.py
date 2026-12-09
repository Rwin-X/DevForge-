"""Top-level, picklable functions for run_process. Dicts in, dicts out. No Qt imports."""

from __future__ import annotations

from typing import Any

from .analysis import analyze
from .generator import generate
from .puzzle import Puzzle


def generate_job(spec: dict[str, Any]) -> dict[str, Any]:
    return generate(spec)


def analyze_job(puzzle_data: dict[str, Any], time_limit: float = 20.0) -> dict[str, Any]:
    return analyze(Puzzle.from_dict(puzzle_data), time_limit)
