"""Rating, solution analysis and conflict detection. No Qt imports."""

from __future__ import annotations

import time
from typing import Any

from .engine import Engine
from .model import Model
from .puzzle import Puzzle

LABELS = {0: "Easy", 1: "Medium", 2: "Hard", 3: "Expert"}


def rate(puzzle: Puzzle, deadline: float | None = None) -> dict[str, Any]:
    """Grade a puzzle by the strongest technique it needs.

    Easy    solved by singles and clue arithmetic alone
    Medium  needs pairs/triples or pointing/claiming
    Hard    needs a small amount of guessing
    Expert  needs a lot of guessing
    """
    model = Model(puzzle)
    engine = Engine(model)
    clues = len(puzzle.givens)
    dom = model.initial_domains()
    solved, _ = engine.solve_by_logic(dom, 0)
    if solved:
        return {"level": 0, "label": LABELS[0], "clues": clues, "unique": True, "nodes": 0}
    solved, _ = engine.solve_by_logic(dom, 1)
    if solved:
        return {"level": 1, "label": LABELS[1], "clues": clues, "unique": True, "nodes": 0}
    solutions, status = engine.search(dom, limit=2, level=1, deadline=deadline)
    nodes = engine.nodes
    if status != "complete" and len(solutions) < 2:
        return {"level": None, "label": "Unrated", "clues": clues, "unique": None, "nodes": nodes}
    if not solutions:
        return {"level": None, "label": "No solution", "clues": clues, "unique": False, "nodes": nodes}
    if len(solutions) > 1:
        return {"level": None, "label": "Multiple solutions", "clues": clues, "unique": False, "nodes": nodes}
    threshold = max(3, len(model.cells) // 27)  # guesses needed beyond logic
    level = 2 if nodes <= threshold else 3
    return {"level": level, "label": LABELS[level], "clues": clues, "unique": True, "nodes": nodes}


def analyze(puzzle: Puzzle, time_limit: float = 20.0) -> dict[str, Any]:
    """Solve a puzzle and report whether the solution is unique."""
    started = time.monotonic()
    deadline = started + time_limit
    model = Model(puzzle)
    engine = Engine(model)
    solutions, status = engine.search(model.initial_domains(), limit=2, level=0, deadline=deadline)
    elapsed = time.monotonic() - started
    if len(solutions) >= 2:
        state = "multiple"
    elif len(solutions) == 1 and status == "complete":
        state = "unique"
    elif status == "timeout":
        state = "timeout"
    elif not solutions:
        state = "none"
    else:
        state = "timeout"
    result: dict[str, Any] = {
        "state": state,
        "solution": solutions[0] if solutions else None,
        "second": solutions[1] if len(solutions) > 1 else None,
        "elapsed": elapsed,
        "nodes": engine.nodes,
        "rating": None,
    }
    if state == "unique":
        remaining = max(1.0, deadline - time.monotonic())
        result["rating"] = rate(puzzle, deadline=time.monotonic() + remaining)
    return result


def find_conflicts(model: Model, values: list[int]) -> set[int]:
    """Cells that already break a rule, judged only from the digits placed so far."""
    bad: set[int] = set()
    for group in model.groups:
        seen: dict[int, int] = {}
        for c in group.cells:
            d = values[c]
            if not d:
                continue
            if d in seen:
                bad.add(c)
                bad.add(seen[d])
            else:
                seen[d] = c
    base = model.initial_domains({})
    dom = list(base)
    for c in model.cells:
        d = values[c]
        if d:
            bit = 1 << (d - 1)
            if not (base[c] & bit):
                bad.add(c)  # contradicts a parity clue
            dom[c] = bit
    for cons in model.constraints:
        if not any(values[c] for c in cons.cells):
            continue
        scratch = dom.copy()
        if not cons.propagate(scratch, []):
            for c in cons.cells:
                if values[c]:
                    bad.add(c)
    return bad
