"""Puzzle description: layout, global rules and variant clues.

Pure data. No Qt imports. A cell is addressed by a flat index ``row * width + col``.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from typing import Any

SYMBOLS = "123456789ABCDEFGHIJKLMNOP"

# Global rules that can be combined freely (subject to availability, see layouts.available_rules).
GLOBAL_RULES = (
    "diagonal",
    "windoku",
    "anti_knight",
    "anti_king",
    "non_consecutive",
    "disjoint",
    "asterisk",
)

RULE_TITLES = {
    "diagonal": "Diagonal (X)",
    "windoku": "Windoku (hyper boxes)",
    "anti_knight": "Anti-knight",
    "anti_king": "Anti-king",
    "non_consecutive": "Non-consecutive",
    "disjoint": "Disjoint groups",
    "asterisk": "Asterisk",
}

RULE_HELP = {
    "diagonal": "Both main diagonals contain every digit once.",
    "windoku": "Four extra 3x3 boxes also contain every digit once.",
    "anti_knight": "Cells a chess knight move apart cannot hold the same digit.",
    "anti_king": "Cells a chess king move apart cannot hold the same digit.",
    "non_consecutive": "Orthogonally adjacent cells cannot hold consecutive digits.",
    "disjoint": "Cells in the same position of each box form an extra group.",
    "asterisk": "A fixed star-shaped set of nine cells contains every digit once.",
}

# Extra clue families a puzzle can carry.
CLUE_FIELDS = (
    "cages",
    "thermos",
    "arrows",
    "dots",
    "inequalities",
    "renbans",
    "whispers",
    "parity",
)


def symbol(digit: int) -> str:
    """Printable symbol for a digit value (1..25)."""
    return SYMBOLS[digit - 1]


def digit_of(char: str) -> int:
    """Digit value for a symbol, or 0 when the character is not a digit symbol."""
    idx = SYMBOLS.find(char.upper())
    return idx + 1 if idx >= 0 else 0


@dataclass
class Puzzle:
    kind: str = "standard"  # standard | jigsaw | samurai
    size: int = 9  # number of distinct digits (and cells per unit)
    width: int = 9
    height: int = 9
    active: list[bool] = field(default_factory=list)
    regions: list[int] = field(default_factory=list)  # region id per cell, -1 when inactive
    subgrids: list[list[int]] = field(default_factory=lambda: [[0, 0]])  # [row0, col0] of each size x size grid
    rules: list[str] = field(default_factory=list)
    givens: dict[int, int] = field(default_factory=dict)
    cages: list[list[Any]] = field(default_factory=list)  # [[cells...], total]
    thermos: list[list[int]] = field(default_factory=list)  # bulb first
    arrows: list[list[int]] = field(default_factory=list)  # circle first, then arrow cells
    dots: list[list[Any]] = field(default_factory=list)  # [cell_a, cell_b, "white" | "black"]
    inequalities: list[list[int]] = field(default_factory=list)  # [a, b] means value(a) < value(b)
    renbans: list[list[int]] = field(default_factory=list)
    whispers: list[list[int]] = field(default_factory=list)
    parity: dict[int, str] = field(default_factory=dict)  # cell -> "even" | "odd"
    title: str = ""

    # ----- geometry helpers -------------------------------------------------

    @property
    def cell_count(self) -> int:
        return self.width * self.height

    def rc(self, cell: int) -> tuple[int, int]:
        return divmod(cell, self.width)

    def index(self, row: int, col: int) -> int:
        return row * self.width + col

    def in_bounds(self, row: int, col: int) -> bool:
        return 0 <= row < self.height and 0 <= col < self.width

    def is_active(self, row: int, col: int) -> bool:
        return self.in_bounds(row, col) and self.active[row * self.width + col]

    def active_cells(self) -> list[int]:
        return [i for i, a in enumerate(self.active) if a]

    def has_clues(self) -> bool:
        return any(bool(getattr(self, name)) for name in CLUE_FIELDS)

    # ----- copying and serialisation ---------------------------------------

    def copy(self) -> "Puzzle":
        return copy.deepcopy(self)

    def clear_clues(self) -> None:
        for name in CLUE_FIELDS:
            value = getattr(self, name)
            value.clear()

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": "sudokuforge/1",
            "kind": self.kind,
            "size": self.size,
            "width": self.width,
            "height": self.height,
            "active": [1 if a else 0 for a in self.active],
            "regions": list(self.regions),
            "subgrids": [list(s) for s in self.subgrids],
            "rules": list(self.rules),
            "givens": {str(k): v for k, v in self.givens.items()},
            "cages": [[list(c), int(t)] for c, t in self.cages],
            "thermos": [list(t) for t in self.thermos],
            "arrows": [list(a) for a in self.arrows],
            "dots": [[a, b, kind] for a, b, kind in self.dots],
            "inequalities": [list(p) for p in self.inequalities],
            "renbans": [list(r) for r in self.renbans],
            "whispers": [list(w) for w in self.whispers],
            "parity": {str(k): v for k, v in self.parity.items()},
            "title": self.title,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Puzzle":
        try:
            p = cls(
                kind=data["kind"],
                size=int(data["size"]),
                width=int(data["width"]),
                height=int(data["height"]),
                active=[bool(a) for a in data["active"]],
                regions=[int(r) for r in data["regions"]],
                subgrids=[[int(a), int(b)] for a, b in data.get("subgrids", [[0, 0]])],
                rules=[str(r) for r in data.get("rules", [])],
                givens={int(k): int(v) for k, v in data.get("givens", {}).items()},
                cages=[[[int(x) for x in c], int(t)] for c, t in data.get("cages", [])],
                thermos=[[int(x) for x in t] for t in data.get("thermos", [])],
                arrows=[[int(x) for x in a] for a in data.get("arrows", [])],
                dots=[[int(a), int(b), str(k)] for a, b, k in data.get("dots", [])],
                inequalities=[[int(a), int(b)] for a, b in data.get("inequalities", [])],
                renbans=[[int(x) for x in r] for r in data.get("renbans", [])],
                whispers=[[int(x) for x in w] for w in data.get("whispers", [])],
                parity={int(k): str(v) for k, v in data.get("parity", {}).items()},
                title=str(data.get("title", "")),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Invalid puzzle data: {exc}") from exc
        p.validate()
        return p

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), separators=(",", ":"))

    @classmethod
    def from_json(cls, text: str) -> "Puzzle":
        return cls.from_dict(json.loads(text))

    def validate(self) -> None:
        """Raise ValueError when the structure is inconsistent."""
        n = self.size
        total = self.width * self.height
        if not 2 <= n <= len(SYMBOLS):
            raise ValueError(f"Unsupported size {n}")
        if len(self.active) != total or len(self.regions) != total:
            raise ValueError("Layout arrays do not match the grid dimensions")
        for cell, digit in self.givens.items():
            if not (0 <= cell < total and self.active[cell]):
                raise ValueError(f"Given on an inactive cell: {cell}")
            if not 1 <= digit <= n:
                raise ValueError(f"Given value out of range: {digit}")

        def check_cells(cells: list[int]) -> None:
            for c in cells:
                if not (0 <= c < total and self.active[c]):
                    raise ValueError(f"Clue references an invalid cell: {c}")

        for cells, _total in self.cages:
            check_cells(cells)
        for name in ("thermos", "arrows", "inequalities", "renbans", "whispers"):
            for cells in getattr(self, name):
                check_cells(cells)
        for a, b, _kind in self.dots:
            check_cells([a, b])
        check_cells(list(self.parity))

    # ----- text import / export --------------------------------------------

    def givens_string(self) -> str:
        """One character per active cell in row-major order; '.' for empty."""
        out = []
        for cell in range(self.cell_count):
            if not self.active[cell]:
                continue
            d = self.givens.get(cell, 0)
            out.append(symbol(d) if d else ".")
        return "".join(out)

    def apply_givens_string(self, text: str) -> int:
        """Replace the givens from a text of one char per active cell. Returns the count set."""
        chars = [ch for ch in text if not ch.isspace()]
        cells = self.active_cells()
        if len(chars) != len(cells):
            raise ValueError(f"Expected {len(cells)} characters, got {len(chars)}")
        new: dict[int, int] = {}
        for cell, ch in zip(cells, chars):
            if ch in ".0-_*":
                continue
            d = digit_of(ch)
            if not 1 <= d <= self.size:
                raise ValueError(f"Invalid character {ch!r} for a size {self.size} puzzle")
            new[cell] = d
        self.givens = new
        return len(new)
