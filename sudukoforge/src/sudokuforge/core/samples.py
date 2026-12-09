"""Built-in starter puzzle so the application opens with something playable."""

from __future__ import annotations

from . import layouts
from .game import Game

SAMPLE_GIVENS = "530070000600195000098000060800060003400803001700020006060000280000419005000080079"
SAMPLE_SOLUTION = "534678912672195348198342567859761423426853791713924856961537284287419635345286179"


def sample_game() -> Game:
    puzzle = layouts.make_standard(9)
    puzzle.apply_givens_string(SAMPLE_GIVENS)
    puzzle.title = "Starter puzzle"
    return Game(puzzle, [int(ch) for ch in SAMPLE_SOLUTION])
