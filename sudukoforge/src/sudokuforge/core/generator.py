"""Puzzle generation for every supported variant. No Qt imports.

Pipeline: layout -> random solution -> variant clues derived from that solution ->
removal of givens while the puzzle stays uniquely solvable at the requested difficulty.
"""

from __future__ import annotations

import time
from random import Random
from typing import Any

from . import layouts
from .analysis import rate
from .engine import Engine, find_solution
from .model import Model, whisper_threshold
from .puzzle import Puzzle

# Variant key -> clue families added. Global rules are chosen separately.
VARIANTS: dict[str, tuple[str, ...]] = {
    "classic": (),
    "killer": ("killer",),
    "thermo": ("thermo",),
    "arrow": ("arrow",),
    "kropki": ("kropki",),
    "greater": ("greater",),
    "renban": ("renban",),
    "whisper": ("whisper",),
    "even_odd": ("parity",),
    "mixed": ("thermo", "arrow", "kropki"),
}

VARIANT_TITLES = {
    "classic": "Classic (no extra clues)",
    "killer": "Killer (cage sums)",
    "thermo": "Thermo",
    "arrow": "Arrow",
    "kropki": "Kropki dots",
    "greater": "Greater-than",
    "renban": "Renban lines",
    "whisper": "German whisper lines",
    "even_odd": "Even / odd cells",
    "mixed": "Mixed (thermo, arrow, dots)",
}

DIFFICULTIES = ("easy", "medium", "hard", "expert")


def _neighbors(p: Puzzle, cell: int, diagonal: bool) -> list[int]:
    r, c = p.rc(cell)
    steps = ((-1, 0), (1, 0), (0, -1), (0, 1))
    if diagonal:
        steps += ((-1, -1), (-1, 1), (1, -1), (1, 1))
    return [p.index(r + dr, c + dc) for dr, dc in steps if p.is_active(r + dr, c + dc)]


def _count_for(p: Puzzle, divisor: int) -> int:
    return max(2, len(p.active_cells()) // divisor)


# ----- clue decorators: each derives clues from a known solution --------------


def add_killer(p: Puzzle, sol: list[int], rng: Random) -> None:
    unassigned = set(p.active_cells())
    order = sorted(unassigned)
    rng.shuffle(order)
    cages: list[list[Any]] = []
    for start in order:
        if start not in unassigned:
            continue
        target = min(p.size, rng.choices([1, 2, 3, 4, 5], [1, 5, 5, 3, 2])[0])
        cage = [start]
        digits = {sol[start]}
        unassigned.discard(start)
        while len(cage) < target:
            options = [
                o
                for c in cage
                for o in _neighbors(p, c, False)
                if o in unassigned and sol[o] not in digits
            ]
            if not options:
                break
            pick = rng.choice(options)
            cage.append(pick)
            digits.add(sol[pick])
            unassigned.discard(pick)
        cages.append([cage, sum(sol[c] for c in cage)])
    p.cages = cages


def add_thermo(p: Puzzle, sol: list[int], rng: Random) -> None:
    used: set[int] = set()
    cells = p.active_cells()
    wanted = _count_for(p, 18)
    for _ in range(wanted * 12):
        if len(p.thermos) >= wanted:
            break
        starts = [c for c in cells if c not in used and sol[c] <= max(2, p.size // 2)]
        if not starts:
            break
        path = [rng.choice(starts)]
        target = rng.randint(3, min(7, p.size))
        while len(path) < target:
            options = [
                o
                for o in _neighbors(p, path[-1], True)
                if o not in used and o not in path and sol[o] > sol[path[-1]]
            ]
            if not options:
                break
            path.append(rng.choice(options))
        if len(path) >= 3:
            p.thermos.append(path)
            used.update(path)


def add_arrow(p: Puzzle, sol: list[int], rng: Random) -> None:
    used: set[int] = set()
    cells = p.active_cells()
    wanted = _count_for(p, 20)

    def find(path: list[int], remaining: int) -> list[int] | None:
        if remaining == 0:
            return path if len(path) >= 3 else None  # circle + at least two arrow cells
        if len(path) >= 5:
            return None
        options = [
            o
            for o in _neighbors(p, path[-1], True)
            if o not in used and o not in path and 1 <= sol[o] <= remaining
        ]
        rng.shuffle(options)
        for o in options:
            found = find(path + [o], remaining - sol[o])
            if found:
                return found
        return None

    for _ in range(wanted * 20):
        if len(p.arrows) >= wanted:
            break
        free = [c for c in cells if c not in used and sol[c] >= 3]
        if not free:
            break
        circle = rng.choice(free)
        path = find([circle], sol[circle])
        if path:
            p.arrows.append(path)
            used.update(path)


def add_kropki(p: Puzzle, sol: list[int], rng: Random) -> None:
    for cell in p.active_cells():
        r, c = p.rc(cell)
        for dr, dc in ((0, 1), (1, 0)):
            if not p.is_active(r + dr, c + dc):
                continue
            other = p.index(r + dr, c + dc)
            a, b = sol[cell], sol[other]
            kinds = []
            if abs(a - b) == 1:
                kinds.append("white")
            if a == 2 * b or b == 2 * a:
                kinds.append("black")
            if kinds and rng.random() < 0.6:
                p.dots.append([cell, other, rng.choice(kinds)])


def add_greater(p: Puzzle, sol: list[int], rng: Random) -> None:
    for cell in p.active_cells():
        r, c = p.rc(cell)
        for dr, dc in ((0, 1), (1, 0)):
            if not p.is_active(r + dr, c + dc):
                continue
            other = p.index(r + dr, c + dc)
            if sol[cell] == sol[other] or rng.random() > 0.28:
                continue
            low, high = (cell, other) if sol[cell] < sol[other] else (other, cell)
            p.inequalities.append([low, high])


def add_renban(p: Puzzle, sol: list[int], rng: Random) -> None:
    used: set[int] = set()
    cells = p.active_cells()
    wanted = _count_for(p, 20)

    def grow(path: list[int], target: int) -> list[int] | None:
        digits = [sol[c] for c in path]
        if len(set(digits)) != len(digits) or max(digits) - min(digits) > target - 1:
            return None
        if len(path) == target:
            return path if max(digits) - min(digits) == target - 1 else None
        options = [o for o in _neighbors(p, path[-1], False) if o not in used and o not in path]
        rng.shuffle(options)
        for o in options:
            found = grow(path + [o], target)
            if found:
                return found
        return None

    for _ in range(wanted * 30):
        if len(p.renbans) >= wanted:
            break
        free = [c for c in cells if c not in used]
        if not free:
            break
        target = rng.randint(3, min(5, p.size))
        path = grow([rng.choice(free)], target)
        if path:
            p.renbans.append(path)
            used.update(path)


def add_whisper(p: Puzzle, sol: list[int], rng: Random) -> None:
    used: set[int] = set()
    cells = p.active_cells()
    wanted = _count_for(p, 20)
    gap = whisper_threshold(p.size)
    for _ in range(wanted * 20):
        if len(p.whispers) >= wanted:
            break
        free = [c for c in cells if c not in used]
        if not free:
            break
        path = [rng.choice(free)]
        target = rng.randint(4, 7)
        while len(path) < target:
            options = [
                o
                for o in _neighbors(p, path[-1], False)
                if o not in used and o not in path and abs(sol[o] - sol[path[-1]]) >= gap
            ]
            if not options:
                break
            path.append(rng.choice(options))
        if len(path) >= 3:
            p.whispers.append(path)
            used.update(path)


def add_parity(p: Puzzle, sol: list[int], rng: Random) -> None:
    for cell in p.active_cells():
        if rng.random() < 0.4:
            p.parity[cell] = "even" if sol[cell] % 2 == 0 else "odd"


DECORATORS = {
    "killer": add_killer,
    "thermo": add_thermo,
    "arrow": add_arrow,
    "kropki": add_kropki,
    "greater": add_greater,
    "renban": add_renban,
    "whisper": add_whisper,
    "parity": add_parity,
}


# ----- carving ---------------------------------------------------------------


def _clue_floor(difficulty: str, cell_count: int, has_clues: bool) -> int:
    """Stop removing at this many givens. Expert has no floor."""
    if difficulty == "hard":
        return int(cell_count * (0.10 if has_clues else 0.30))
    return 0


def carve(
    puzzle: Puzzle,
    solution: list[int],
    difficulty: str,
    rng: Random,
    deadline: float,
    symmetric: bool = True,
) -> bool:
    """Remove givens in place. Returns True when the pass finished before the deadline."""
    cells = puzzle.active_cells()
    model = Model(puzzle)
    engine = Engine(model)
    givens = {c: solution[c] for c in cells}
    floor = _clue_floor(difficulty, len(cells), puzzle.has_clues())

    def acceptable(trial: dict[int, int]) -> bool:
        dom = model.initial_domains(trial)
        if difficulty == "easy":
            return engine.solve_by_logic(dom, 0)[0]
        if difficulty == "medium":
            return engine.solve_by_logic(dom, 1)[0]
        until = min(deadline, time.monotonic() + 3.0)
        found, status = engine.search(dom, limit=2, level=0, deadline=until, node_limit=6000)
        return len(found) == 1 and status == "complete"

    order = list(cells)
    rng.shuffle(order)
    finished = True
    for cell in order:
        if time.monotonic() > deadline:
            finished = False
            break
        if cell not in givens:
            continue
        removal = [cell]
        if symmetric:
            r, c = puzzle.rc(cell)
            partner = puzzle.index(puzzle.height - 1 - r, puzzle.width - 1 - c)
            if partner != cell and partner in givens and puzzle.active[partner]:
                removal.append(partner)
        if len(givens) - len(removal) < floor:
            continue
        trial = {c: d for c, d in givens.items() if c not in removal}
        if acceptable(trial):
            givens = trial
    puzzle.givens = givens
    return finished


# ----- entry point -------------------------------------------------------------

TARGET_LEVEL = {"easy": 0, "medium": 1, "hard": 2, "expert": 3}


def _distance(difficulty: str, rating: dict[str, Any]) -> tuple[int, int]:
    """Lower is better. Unusable ratings sort last; expert prefers the hardest candidate."""
    level = rating.get("level")
    if level is None or not rating.get("unique"):
        return (99, 0)
    if difficulty == "expert":
        return (3 - level, -rating.get("nodes", 0))
    return (abs(TARGET_LEVEL[difficulty] - level), 0)


def generate(spec: dict[str, Any]) -> dict[str, Any]:
    """Build a puzzle from a specification dict. Picklable in, picklable out.

    spec keys: kind, size, rules, variant, difficulty, seed (optional), time_limit (seconds).
    """
    started = time.monotonic()
    kind = spec.get("kind", "standard")
    size = int(spec.get("size", 9))
    variant = spec.get("variant", "classic")
    difficulty = spec.get("difficulty", "medium")
    if variant not in VARIANTS:
        raise ValueError(f"Unknown variant: {variant}")
    if difficulty not in DIFFICULTIES:
        raise ValueError(f"Unknown difficulty: {difficulty}")
    if size not in layouts.sizes_for(kind):
        raise ValueError(f"Size {size} is not available for the {kind} layout")
    allowed = set(layouts.available_rules(kind, size))
    rules = [r for r in spec.get("rules", []) if r in allowed]
    seed = spec.get("seed")
    if seed is None:
        seed = Random().randrange(1 << 30)
    rng = Random(seed)
    time_limit = float(spec.get("time_limit", 30.0))
    deadline = started + time_limit

    solution: list[int] | None = None
    puzzle: Puzzle | None = None
    failure = "timeout"
    for _attempt in range(6):
        puzzle = layouts.make_layout(kind, size, rng)
        puzzle.rules = list(rules)
        model = Model(puzzle)
        # Half of the budget is reserved for carving
        solution, failure = find_solution(model, rng, deadline=started + time_limit * 0.5)
        if solution is not None:
            break
        if failure == "impossible" and kind != "jigsaw":
            break  # a fixed layout will not become feasible by retrying
    if solution is None or puzzle is None:
        if failure == "impossible":
            raise RuntimeError("These rules admit no valid grid for this layout. Remove one of the extra rules.")
        raise RuntimeError(
            "No valid grid was found within the time limit. The rule combination may be "
            "contradictory or very restrictive; try fewer extra rules or a longer limit."
        )

    for family in VARIANTS[variant]:
        DECORATORS[family](puzzle, solution, rng)

    # Generate and test: carve several times and keep the candidate closest to the target level.
    soft_deadline = started + min(time_limit * 0.45, 15.0) if difficulty in ("hard", "expert") else started + time_limit * 0.65
    tolerance = 1 if len(puzzle.active_cells()) > 150 and difficulty != "expert" else 0  # big grids: accept a near miss
    best: tuple[tuple[int, int], Puzzle, dict[str, Any], bool] | None = None
    for attempt in range(400):
        candidate = puzzle.copy()
        finished = carve(candidate, solution, difficulty, rng, deadline, symmetric=True)
        rating = rate(candidate, deadline=min(deadline, time.monotonic() + 5.0))
        score = _distance(difficulty, rating)
        if best is None or score < best[0]:
            best = (score, candidate, rating, finished)
        exact = rating.get("unique") and rating.get("level") == TARGET_LEVEL[difficulty]
        if exact and difficulty != "expert":
            break
        if tolerance and score[0] <= tolerance:
            break
        if difficulty == "expert" and rating.get("level") == 3 and attempt >= 2:
            break
        if time.monotonic() > soft_deadline or not finished:
            break
    assert best is not None
    _score, final, rating, finished = best
    final.title = f"{VARIANT_TITLES[variant]} - {kind} {size}"
    return {
        "puzzle": final.to_dict(),
        "solution": solution,
        "rating": rating,
        "requested": difficulty,
        "time_limited": not finished,
        "elapsed": time.monotonic() - started,
        "seed": seed,
    }
