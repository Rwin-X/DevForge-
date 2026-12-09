"""Grid layouts and rule availability. No Qt imports."""

from __future__ import annotations

import random
from collections import deque

from .puzzle import GLOBAL_RULES, Puzzle

STANDARD_SIZES = (4, 6, 8, 9, 12, 16)
SAMURAI_SIZE = 9
SAMURAI_ORIGINS = ((0, 0), (0, 12), (6, 6), (12, 0), (12, 12))
SAMURAI_DIM = 21

# (rows per box, columns per box) for every supported size
BOX_SHAPES = {4: (2, 2), 6: (2, 3), 8: (2, 4), 9: (3, 3), 12: (3, 4), 16: (4, 4)}

KINDS = ("standard", "jigsaw", "samurai")
KIND_TITLES = {"standard": "Standard", "jigsaw": "Jigsaw (irregular regions)", "samurai": "Samurai (five grids)"}

# The star shape used by the asterisk rule on a 9x9 grid (row, col).
ASTERISK_CELLS = ((4, 4), (1, 4), (7, 4), (4, 1), (4, 7), (2, 2), (2, 6), (6, 2), (6, 6))
WINDOKU_ORIGINS = ((1, 1), (1, 5), (5, 1), (5, 5))


def box_shape(size: int) -> tuple[int, int]:
    return BOX_SHAPES[size]


def standard_regions(size: int) -> list[int]:
    br, bc = box_shape(size)
    boxes_per_row = size // bc
    return [(r // br) * boxes_per_row + (c // bc) for r in range(size) for c in range(size)]


def make_standard(size: int) -> Puzzle:
    if size not in BOX_SHAPES:
        raise ValueError(f"Unsupported standard size: {size}")
    return Puzzle(
        kind="standard",
        size=size,
        width=size,
        height=size,
        active=[True] * (size * size),
        regions=standard_regions(size),
        subgrids=[[0, 0]],
    )


def make_samurai() -> Puzzle:
    dim = SAMURAI_DIM
    active = [False] * (dim * dim)
    regions = [-1] * (dim * dim)
    for r0, c0 in SAMURAI_ORIGINS:
        for r in range(r0, r0 + 9):
            for c in range(c0, c0 + 9):
                cell = r * dim + c
                active[cell] = True
                regions[cell] = (r // 3) * (dim // 3) + (c // 3)
    # Compact region ids to 0..N-1
    ids = sorted({x for x in regions if x >= 0})
    remap = {old: new for new, old in enumerate(ids)}
    regions = [remap.get(x, -1) for x in regions]
    return Puzzle(
        kind="samurai",
        size=9,
        width=dim,
        height=dim,
        active=active,
        regions=regions,
        subgrids=[[r, c] for r, c in SAMURAI_ORIGINS],
    )


def _connected(cells: list[int], size: int, member: set[int]) -> bool:
    if not cells:
        return False
    seen = {cells[0]}
    queue = deque([cells[0]])
    while queue:
        cur = queue.popleft()
        r, c = divmod(cur, size)
        for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
            if 0 <= nr < size and 0 <= nc < size:
                nxt = nr * size + nc
                if nxt in member and nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
    return len(seen) == len(cells)


def random_jigsaw_regions(size: int, rng: random.Random, iterations: int | None = None) -> list[int]:
    """Irregular, connected regions of equal size.

    Starts from the rectangular boxes and repeatedly exchanges one boundary cell of a
    region with one boundary cell of a neighbouring region, keeping both regions connected.
    """
    regions = standard_regions(size)
    members: dict[int, set[int]] = {}
    for cell, reg in enumerate(regions):
        members.setdefault(reg, set()).add(cell)
    total = size * size

    def neighbours_in(cell: int, region: int) -> bool:
        r, c = divmod(cell, size)
        for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
            if 0 <= nr < size and 0 <= nc < size and regions[nr * size + nc] == region:
                return True
        return False

    iterations = iterations or 40 * total
    for _ in range(iterations):
        c = rng.randrange(total)
        a = regions[c]
        r, col = divmod(c, size)
        others = {
            regions[nr * size + nc]
            for nr, nc in ((r - 1, col), (r + 1, col), (r, col - 1), (r, col + 1))
            if 0 <= nr < size and 0 <= nc < size and regions[nr * size + nc] != a
        }
        if not others:
            continue
        b = rng.choice(sorted(others))
        candidates = [d for d in members[b] if d != c and neighbours_in(d, a)]
        if not candidates:
            continue
        d = rng.choice(candidates)
        members[a].remove(c)
        members[a].add(d)
        members[b].remove(d)
        members[b].add(c)
        if _connected(list(members[a]), size, members[a]) and _connected(list(members[b]), size, members[b]):
            regions[c], regions[d] = b, a
        else:
            members[a].remove(d)
            members[a].add(c)
            members[b].remove(c)
            members[b].add(d)
    return regions


def regions_from_text(size: int, text: str) -> list[int]:
    """Parse one label character per cell into region ids (size x size grid)."""
    chars = [ch for ch in text if not ch.isspace()]
    if len(chars) != size * size:
        raise ValueError(f"Expected {size * size} characters, got {len(chars)}")
    labels: dict[str, list[int]] = {}
    for cell, ch in enumerate(chars):
        labels.setdefault(ch, []).append(cell)
    if len(labels) != size:
        raise ValueError(f"Expected {size} different region labels, found {len(labels)}")
    regions = [0] * (size * size)
    for number, cells in enumerate(labels.values()):
        if len(cells) != size:
            raise ValueError(f"A region has {len(cells)} cells, expected {size}")
        if not _connected(cells, size, set(cells)):
            raise ValueError("Every region must be one connected shape")
        for cell in cells:
            regions[cell] = number
    return regions


def make_jigsaw(size: int, rng: random.Random | None = None) -> Puzzle:
    rng = rng or random.Random()
    p = make_standard(size)
    p.kind = "jigsaw"
    p.regions = random_jigsaw_regions(size, rng)
    return p


def make_layout(kind: str, size: int, rng: random.Random | None = None) -> Puzzle:
    if kind == "standard":
        return make_standard(size)
    if kind == "jigsaw":
        return make_jigsaw(size, rng)
    if kind == "samurai":
        return make_samurai()
    raise ValueError(f"Unknown layout kind: {kind}")


def sizes_for(kind: str) -> tuple[int, ...]:
    if kind == "samurai":
        return (SAMURAI_SIZE,)
    return STANDARD_SIZES


def available_rules(kind: str, size: int) -> tuple[str, ...]:
    """Global rules that make sense for the given layout."""
    rules = ["diagonal", "anti_knight", "anti_king", "non_consecutive"]
    if kind == "standard":
        rules.append("disjoint")
        if size == 9:
            rules += ["windoku", "asterisk"]
    order = {name: i for i, name in enumerate(GLOBAL_RULES)}
    return tuple(sorted(rules, key=order.__getitem__))
