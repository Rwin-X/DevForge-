"""Validated edits for the puzzle editor. No Qt imports.

Every function returns an error message, or None when the edit was applied.
"""

from __future__ import annotations

from .puzzle import Puzzle

# kind -> (title, minimum number of selected cells, needs an order of selection)
CLUE_KINDS: dict[str, tuple[str, int]] = {
    "cage": ("Killer cage", 1),
    "thermo": ("Thermometer", 2),
    "arrow": ("Arrow (circle first)", 3),
    "white_dot": ("White dot (consecutive)", 2),
    "black_dot": ("Black dot (double)", 2),
    "less": ("Inequality (first < second)", 2),
    "renban": ("Renban line", 2),
    "whisper": ("Whisper line", 2),
    "even": ("Even cells", 1),
    "odd": ("Odd cells", 1),
}


def _adjacent(p: Puzzle, a: int, b: int, diagonal: bool) -> bool:
    ra, ca = p.rc(a)
    rb, cb = p.rc(b)
    dr, dc = abs(ra - rb), abs(ca - cb)
    if diagonal:
        return max(dr, dc) == 1
    return dr + dc == 1


def _check_path(p: Puzzle, cells: list[int], diagonal: bool) -> str | None:
    if len(set(cells)) != len(cells):
        return "A cell appears twice in the selection."
    for a, b in zip(cells, cells[1:]):
        if not _adjacent(p, a, b, diagonal):
            kind = "touch" if diagonal else "be orthogonal neighbours"
            return f"Consecutive selected cells must {kind}."
    return None


def set_given(p: Puzzle, cell: int, digit: int) -> str | None:
    if not (0 <= cell < p.cell_count and p.active[cell]):
        return "That cell is not part of the grid."
    if digit == 0:
        p.givens.pop(cell, None)
        return None
    if not 1 <= digit <= p.size:
        return f"Digits go from 1 to {p.size}."
    if p.parity.get(cell) == "even" and digit % 2:
        return "That cell is marked even."
    if p.parity.get(cell) == "odd" and digit % 2 == 0:
        return "That cell is marked odd."
    p.givens[cell] = digit
    return None


def remove_clues_at(p: Puzzle, cells: list[int]) -> int:
    """Delete every clue that touches one of the cells. Returns how many were removed."""
    hit = set(cells)
    removed = 0

    def keep(lst: list, cell_of) -> list:
        nonlocal removed
        kept = [item for item in lst if not (set(cell_of(item)) & hit)]
        removed += len(lst) - len(kept)
        return kept

    p.cages = keep(p.cages, lambda item: item[0])
    p.thermos = keep(p.thermos, lambda item: item)
    p.arrows = keep(p.arrows, lambda item: item)
    p.dots = keep(p.dots, lambda item: item[:2])
    p.inequalities = keep(p.inequalities, lambda item: item)
    p.renbans = keep(p.renbans, lambda item: item)
    p.whispers = keep(p.whispers, lambda item: item)
    for cell in list(p.parity):
        if cell in hit:
            del p.parity[cell]
            removed += 1
    return removed


def add_clue(p: Puzzle, kind: str, cells: list[int], total: int | None = None) -> str | None:
    """Add a clue built from the selected cells (in selection order)."""
    if kind not in CLUE_KINDS:
        return f"Unknown clue type: {kind}"
    title, minimum = CLUE_KINDS[kind]
    if len(cells) < minimum:
        return f"{title} needs at least {minimum} selected cell(s)."
    if any(not (0 <= c < p.cell_count and p.active[c]) for c in cells):
        return "The selection includes cells outside the grid."

    if kind == "cage":
        if len(set(cells)) != len(cells):
            return "A cell appears twice in the selection."
        if len(cells) > p.size:
            return f"A cage cannot have more than {p.size} cells."
        used = {c for cage_cells, _t in p.cages for c in cage_cells}
        if used & set(cells):
            return "A selected cell already belongs to another cage."
        if total is None:
            return "Enter the cage sum."
        low = len(cells) * (len(cells) + 1) // 2
        high = sum(range(p.size - len(cells) + 1, p.size + 1))
        if not low <= total <= high:
            return f"For {len(cells)} different digits the sum must be between {low} and {high}."
        p.cages.append([list(cells), int(total)])
        return None

    if kind in ("thermo", "arrow"):
        err = _check_path(p, cells, diagonal=True)
        if err:
            return err
        (p.thermos if kind == "thermo" else p.arrows).append(list(cells))
        return None

    if kind in ("white_dot", "black_dot", "less"):
        if len(cells) != 2:
            return "Select exactly two cells."
        if not _adjacent(p, cells[0], cells[1], diagonal=False):
            return "The two cells must be orthogonal neighbours."
        if kind == "less":
            p.inequalities.append([cells[0], cells[1]])
        else:
            a, b = sorted(cells)
            p.dots = [d for d in p.dots if (d[0], d[1]) != (a, b)]
            p.dots.append([a, b, "white" if kind == "white_dot" else "black"])
        return None

    if kind in ("renban", "whisper"):
        err = _check_path(p, cells, diagonal=False)
        if err:
            return err
        if kind == "renban":
            if len(cells) > p.size:
                return f"A renban line cannot have more than {p.size} cells."
            p.renbans.append(list(cells))
        else:
            p.whispers.append(list(cells))
        return None

    # even / odd
    mark = "even" if kind == "even" else "odd"
    for c in cells:
        given = p.givens.get(c)
        if given and (given % 2 == 0) != (mark == "even"):
            return "A selected cell holds a digit of the other parity."
        p.parity[c] = mark
    return None
