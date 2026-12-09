"""Turns a Puzzle into groups (all-different sets) and propagators. No Qt imports."""

from __future__ import annotations

from dataclasses import dataclass

from . import layouts
from .constraints import ArrowSum, Binary, CageSum, Renban
from .puzzle import Puzzle

KNIGHT_MOVES = ((1, 2), (2, 1), (-1, 2), (-2, 1), (1, -2), (2, -1), (-1, -2), (-2, -1))
KING_MOVES = ((1, 1), (1, -1), (-1, 1), (-1, -1), (0, 1), (1, 0), (0, -1), (-1, 0))


@dataclass(frozen=True)
class Group:
    cells: tuple[int, ...]
    full: bool  # True when the group holds every digit exactly once
    label: str


def whisper_threshold(n: int) -> int:
    """Minimum difference between neighbours on a whisper line (5 on a 9x9 grid)."""
    return (n + 1) // 2


class Model:
    def __init__(self, puzzle: Puzzle):
        self.puzzle = puzzle
        self.n = puzzle.size
        self.full = (1 << self.n) - 1
        self.cells = puzzle.active_cells()
        total = puzzle.cell_count
        self.groups: list[Group] = []
        self.cell_groups: list[list[int]] = [[] for _ in range(total)]
        self.constraints: list = []
        self.cell_cons: list[list[int]] = [[] for _ in range(total)]
        self._even = sum(1 << (d - 1) for d in range(2, self.n + 1, 2))
        self._odd = self.full & ~self._even
        self._build_units()
        self.basic_group_count = len(self.groups)
        self._build_rules()
        self._build_clues()
        self.peer_sets = self._peer_sets()

    # ----- builders ---------------------------------------------------------

    def add_group(self, cells, full: bool, label: str) -> None:
        group = Group(tuple(cells), full, label)
        idx = len(self.groups)
        self.groups.append(group)
        for c in group.cells:
            self.cell_groups[c].append(idx)

    def _add_pair(self, a: int, b: int, label: str) -> None:
        if set(self.cell_groups[a]) & set(self.cell_groups[b]):
            return
        self.add_group((a, b), False, label)

    def add_constraint(self, constraint) -> None:
        idx = len(self.constraints)
        self.constraints.append(constraint)
        for c in constraint.cells:
            self.cell_cons[c].append(idx)

    def _build_units(self) -> None:
        p, n = self.puzzle, self.n
        multi = len(p.subgrids) > 1
        for g, (r0, c0) in enumerate(p.subgrids):
            suffix = f" of grid {g + 1}" if multi else ""
            for i in range(n):
                self.add_group([p.index(r0 + i, c0 + j) for j in range(n)], True, f"row {r0 + i + 1}{suffix}")
            for j in range(n):
                self.add_group([p.index(r0 + i, c0 + j) for i in range(n)], True, f"column {c0 + j + 1}{suffix}")
        by_region: dict[int, list[int]] = {}
        for cell in self.cells:
            by_region.setdefault(p.regions[cell], []).append(cell)
        word = "region" if p.kind == "jigsaw" else "box"
        for number, (reg, cells) in enumerate(sorted(by_region.items()), start=1):
            if len(cells) != n:
                raise ValueError(f"Region {reg} has {len(cells)} cells, expected {n}")
            self.add_group(cells, True, f"{word} {number}")

    def _build_rules(self) -> None:
        p, n = self.puzzle, self.n
        rules = set(p.rules)
        if "diagonal" in rules:
            for g, (r0, c0) in enumerate(p.subgrids):
                suffix = f" of grid {g + 1}" if len(p.subgrids) > 1 else ""
                self.add_group([p.index(r0 + i, c0 + i) for i in range(n)], True, f"diagonal{suffix}")
                self.add_group([p.index(r0 + i, c0 + n - 1 - i) for i in range(n)], True, f"anti-diagonal{suffix}")
        if "windoku" in rules and n == 9 and p.kind == "standard":
            for k, (r0, c0) in enumerate(layouts.WINDOKU_ORIGINS, start=1):
                cells = [p.index(r0 + i, c0 + j) for i in range(3) for j in range(3)]
                self.add_group(cells, True, f"hyper box {k}")
        if "asterisk" in rules and n == 9 and p.kind == "standard":
            self.add_group([p.index(r, c) for r, c in layouts.ASTERISK_CELLS], True, "asterisk")
        if "disjoint" in rules and p.kind == "standard":
            br, bc = layouts.box_shape(n)
            for i in range(br):
                for j in range(bc):
                    cells = [
                        p.index(r, c)
                        for r in range(i, n, br)
                        for c in range(j, n, bc)
                    ]
                    self.add_group(cells, True, f"disjoint group {i * bc + j + 1}")
        for cell in self.cells:
            r, c = p.rc(cell)
            if "anti_knight" in rules:
                for dr, dc in KNIGHT_MOVES:
                    if p.is_active(r + dr, c + dc):
                        other = p.index(r + dr, c + dc)
                        if other > cell:
                            self._add_pair(cell, other, "knight move")
            if "anti_king" in rules:
                for dr, dc in KING_MOVES:
                    if p.is_active(r + dr, c + dc):
                        other = p.index(r + dr, c + dc)
                        if other > cell:
                            self._add_pair(cell, other, "king move")
            if "non_consecutive" in rules:
                for dr, dc in ((0, 1), (1, 0)):
                    if p.is_active(r + dr, c + dc):
                        other = p.index(r + dr, c + dc)
                        self.add_constraint(Binary(cell, other, n, lambda x, y: abs(x - y) != 1))

    def _build_clues(self) -> None:
        p, n = self.puzzle, self.n
        for cells, total in p.cages:
            if len(cells) > n:
                raise ValueError("A cage has more cells than there are digits")
            self.add_group(cells, False, "cage")
            self.add_constraint(CageSum(cells, total))
        for line in p.thermos:
            for a, b in zip(line, line[1:]):
                self.add_constraint(Binary(a, b, n, lambda x, y: x < y))
        for a, b in p.inequalities:
            self.add_constraint(Binary(a, b, n, lambda x, y: x < y))
        for arrow in p.arrows:
            if len(arrow) >= 2:
                self.add_constraint(ArrowSum(arrow[0], arrow[1:], n))
        for a, b, kind in p.dots:
            if kind == "white":
                self.add_constraint(Binary(a, b, n, lambda x, y: abs(x - y) == 1))
            else:
                self.add_constraint(Binary(a, b, n, lambda x, y: x == 2 * y or y == 2 * x))
        for line in p.renbans:
            if len(line) > n:
                raise ValueError("A renban line is longer than the digit range")
            self.add_group(line, False, "renban line")
            self.add_constraint(Renban(line, n))
        gap = whisper_threshold(n)
        for line in p.whispers:
            for a, b in zip(line, line[1:]):
                self.add_constraint(Binary(a, b, n, lambda x, y, g=gap: abs(x - y) >= g))

    def _peer_sets(self) -> list[frozenset[int]]:
        peers: list[frozenset[int]] = [frozenset() for _ in range(self.puzzle.cell_count)]
        for cell in self.cells:
            acc: set[int] = set()
            for gi in self.cell_groups[cell]:
                if gi < self.basic_group_count:
                    acc.update(self.groups[gi].cells)
            acc.discard(cell)
            peers[cell] = frozenset(acc)
        return peers

    # ----- domains ----------------------------------------------------------

    def initial_domains(self, values: dict[int, int] | None = None) -> list[int]:
        """Domains from parity clues plus the given digits (``values`` overrides puzzle givens)."""
        p = self.puzzle
        dom = [0] * p.cell_count
        for cell in self.cells:
            dom[cell] = self.full
        for cell, kind in p.parity.items():
            dom[cell] &= self._even if kind == "even" else self._odd
        source = p.givens if values is None else values
        for cell, digit in source.items():
            if 1 <= digit <= self.n and dom[cell] is not None:
                dom[cell] &= 1 << (digit - 1)
        return dom
