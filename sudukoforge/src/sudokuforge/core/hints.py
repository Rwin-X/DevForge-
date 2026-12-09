"""Step-by-step hints and candidate lists. No Qt imports."""

from __future__ import annotations

from typing import Any

from .engine import Engine
from .model import Model


def cell_name(model: Model, cell: int) -> str:
    r, c = model.puzzle.rc(cell)
    return f"R{r + 1}C{c + 1}"


def direct_candidates(model: Model, values: list[int]) -> list[int]:
    """Candidate masks from direct elimination only (placed digits in shared groups, parity)."""
    dom = model.initial_domains({})
    for cell in model.cells:
        if values[cell]:
            dom[cell] = 1 << (values[cell] - 1)
    result = list(dom)
    for cell in model.cells:
        if values[cell]:
            continue
        mask = dom[cell]
        for gi in model.cell_groups[cell]:
            for other in model.groups[gi].cells:
                d = values[other]
                if d and other != cell:
                    mask &= ~(1 << (d - 1))
        result[cell] = mask
    return result


def _single_digit(mask: int) -> int:
    return mask.bit_length() if mask and not (mask & (mask - 1)) else 0


def next_hint(model: Model, values: list[int], solution: list[int] | None = None) -> dict[str, Any] | None:
    """Describe the simplest next deduction.

    ``values`` holds givens plus the player's digits (0 = empty) and is assumed rule-consistent.
    Returns None when the grid is already full.
    """
    empty = [c for c in model.cells if not values[c]]
    if not empty:
        return None
    cand = direct_candidates(model, values)

    for cell in empty:
        digit = _single_digit(cand[cell])
        if digit:
            return {
                "kind": "naked",
                "cell": cell,
                "digit": digit,
                "highlight": [cell],
                "title": "Naked single",
                "text": f"Every other digit is already excluded in {cell_name(model, cell)}, so it must be {digit}.",
            }

    for group in model.groups:
        if not group.full:
            continue
        placed = 0
        for c in group.cells:
            if values[c]:
                placed |= 1 << (values[c] - 1)
        for d in range(1, model.n + 1):
            bit = 1 << (d - 1)
            if placed & bit:
                continue
            spots = [c for c in group.cells if not values[c] and cand[c] & bit]
            if len(spots) == 1:
                return {
                    "kind": "hidden",
                    "cell": spots[0],
                    "digit": d,
                    "highlight": list(group.cells),
                    "title": "Hidden single",
                    "text": f"In {group.label}, the digit {d} fits in only one cell: {cell_name(model, spots[0])}.",
                }

    engine = Engine(model)
    start = model.initial_domains({c: values[c] for c in model.cells if values[c]})
    for level, title, why in (
        (0, "Clue logic", "Combining the clues (sums, lines, dots, arrows) with the digits already placed forces"),
        (1, "Advanced logic", "Pairs and group intersections combined with the clues force"),
    ):
        work = list(start)
        if not engine.propagate(work, model.cells, level):
            continue
        for cell in empty:
            digit = _single_digit(work[cell])
            if digit:
                return {
                    "kind": "logic",
                    "cell": cell,
                    "digit": digit,
                    "highlight": [cell],
                    "title": title,
                    "text": f"{why} {cell_name(model, cell)} to be {digit}.",
                }

    if solution is not None:
        cell = min(empty, key=lambda c: (cand[c].bit_count(), c))
        digit = solution[cell]
        return {
            "kind": "reveal",
            "cell": cell,
            "digit": digit,
            "highlight": [cell],
            "title": "No direct deduction",
            "text": (
                f"No step is available without trial and error. The solution has {digit} in "
                f"{cell_name(model, cell)}."
            ),
        }
    return {
        "kind": "none",
        "cell": None,
        "digit": None,
        "highlight": [],
        "title": "No direct deduction",
        "text": "No step is available without trial and error.",
    }
