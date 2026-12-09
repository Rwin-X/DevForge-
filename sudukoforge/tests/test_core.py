import random
import time

import pytest

from sudokuforge.core import editing, layouts
from sudokuforge.core.analysis import analyze, find_conflicts, rate
from sudokuforge.core.constraints import ArrowSum, Binary, CageSum, Renban, bits, digits_mask
from sudokuforge.core.engine import Engine, find_solution, random_solution
from sudokuforge.core.game import Game
from sudokuforge.core.generator import VARIANTS, generate
from sudokuforge.core.hints import direct_candidates, next_hint
from sudokuforge.core.model import Model
from sudokuforge.core.puzzle import Puzzle, digit_of, symbol

CLASSIC = "530070000600195000098000060800060003400803001700020006060000280000419005000080079"
CLASSIC_SOLUTION = "534678912672195348198342567859761423426853791713924856961537284287419635345286179"


def classic_puzzle() -> Puzzle:
    p = layouts.make_standard(9)
    p.apply_givens_string(CLASSIC)
    return p


def valid_solution(model: Model, sol: list[int]) -> bool:
    for g in model.groups:
        if g.full and sorted(sol[c] for c in g.cells) != list(range(1, model.n + 1)):
            return False
        if not g.full and len({sol[c] for c in g.cells}) != len(g.cells):
            return False
    dom = [0] * len(sol)
    for c in model.cells:
        dom[c] = 1 << (sol[c] - 1)
    return all(cons.propagate(dom.copy(), []) for cons in model.constraints)


# ----- puzzle data ---------------------------------------------------------------


def test_symbols_roundtrip():
    assert symbol(1) == "1" and symbol(10) == "A" and symbol(16) == "G"
    assert digit_of("a") == 10 and digit_of("?") == 0


def test_givens_string_roundtrip():
    p = classic_puzzle()
    assert p.givens_string().replace(".", "0") == CLASSIC
    with pytest.raises(ValueError):
        p.apply_givens_string("123")


def test_puzzle_json_roundtrip():
    p = layouts.make_samurai()
    p.rules = ["diagonal"]
    p.cages = [[[0, 1], 5]]
    p.dots = [[0, 1, "white"]]
    p.parity = {2: "even"}
    q = Puzzle.from_json(p.to_json())
    assert q.to_dict() == p.to_dict()


def test_invalid_puzzle_rejected():
    data = layouts.make_standard(9).to_dict()
    data["givens"] = {"0": 12}
    with pytest.raises(ValueError):
        Puzzle.from_dict(data)


# ----- layouts -------------------------------------------------------------------


@pytest.mark.parametrize("size", layouts.STANDARD_SIZES)
def test_standard_regions_have_equal_size(size):
    p = layouts.make_standard(size)
    Model(p)  # raises when a region has the wrong size


@pytest.mark.parametrize("size", [4, 6, 9])
def test_jigsaw_regions_connected_and_equal(size):
    p = layouts.make_jigsaw(size, random.Random(5))
    model = Model(p)
    assert len({r for r in p.regions}) == size
    for g in model.groups[2 * size :]:
        assert len(g.cells) == size


@pytest.mark.parametrize("size", [6, 9, 12])
def test_jigsaw_differs_from_boxes(size):
    p = layouts.make_jigsaw(size, random.Random(3))
    assert p.regions != layouts.standard_regions(size)
    irregular = sum(
        1 for reg in range(size)
        if len({(c // size, c % size) for c, r in enumerate(p.regions) if r == reg} ) == size
        and not _is_rectangle([c for c, r in enumerate(p.regions) if r == reg], size)
    )
    assert irregular >= size // 2


def _is_rectangle(cells, size):
    rows = {c // size for c in cells}
    cols = {c % size for c in cells}
    return len(rows) * len(cols) == len(cells)


def test_regions_from_text():
    p = layouts.make_jigsaw(4, random.Random(1))
    letters = "ABCD"
    text = "".join(letters[r] for r in p.regions)
    parsed = layouts.regions_from_text(4, text)

    def partition(regions):
        groups = {}
        for cell, reg in enumerate(regions):
            groups.setdefault(reg, []).append(cell)
        return sorted(groups.values())

    assert partition(parsed) == partition(p.regions)
    with pytest.raises(ValueError):
        layouts.regions_from_text(4, "A" * 16)


def test_samurai_geometry():
    p = layouts.make_samurai()
    model = Model(p)
    assert len(model.cells) == 369
    assert len(model.groups) == 5 * 18 + 41


# ----- constraints ---------------------------------------------------------------


def test_bits_and_mask():
    assert list(bits(0b10110)) == [2, 3, 5]
    assert digits_mask(2, 4) == 0b1110


def test_cage_sum_support():
    dom = [511, 511]
    assert CageSum([0, 1], 3).propagate(dom, [])
    assert dom == [0b11, 0b11]
    dom = [511, 511, 511]
    assert CageSum([0, 1, 2], 6).propagate(dom, [])
    assert dom == [0b111] * 3
    assert not CageSum([0, 1], 2).propagate([511, 511], [])  # two different digits cannot sum to 2


def test_cage_large_is_fast():
    start = time.time()
    dom = [511] * 9
    assert CageSum(list(range(9)), 45).propagate(dom, [])
    assert time.time() - start < 1.0


def test_arrow_sum():
    dom = [511, 0b11, 0b11, 0]
    dom = [511, 0b11, 0b11]
    assert ArrowSum(0, [1, 2], 9).propagate(dom, [])
    assert dom[0] == 0b1110  # circle in {2, 3, 4}
    assert not ArrowSum(0, [1, 2], 9).propagate([0b1, 0b11, 0b11], [])  # circle 1 is too small


def test_arrow_prunes_arrow_cells():
    # circle fixed to 3 -> arrow cells must sum to 3 with two cells: {1, 2}
    dom = [0b100, 511, 511]
    assert ArrowSum(0, [1, 2], 9).propagate(dom, [])
    assert dom[1] == 0b11 and dom[2] == 0b11


def test_renban_windows():
    dom = [0b11, 0b110, 0b100 | 0b1000 | (1 << 8)]
    assert Renban([0, 1, 2], 9).propagate(dom, [])
    assert not dom[2] & (1 << 8)  # 9 cannot take part in a consecutive set here


def test_binary_relations():
    white = Binary(0, 1, 9, lambda x, y: abs(x - y) == 1)
    dom = [1 << 4, 511]  # first cell is 5
    assert white.propagate(dom, [])
    assert dom[1] == (1 << 3) | (1 << 5)  # 4 or 6


# ----- solving ---------------------------------------------------------------------


def test_classic_unique():
    result = analyze(classic_puzzle())
    assert result["state"] == "unique"
    assert "".join(map(str, result["solution"])) == CLASSIC_SOLUTION


def test_multiple_solutions_detected():
    p = layouts.make_standard(9)
    assert analyze(p)["state"] == "multiple"


def test_contradiction_detected():
    p = classic_puzzle()
    p.givens[2] = 5  # duplicates the 5 in row 1
    assert analyze(p)["state"] == "none"


@pytest.mark.parametrize("size", [4, 6, 8, 12, 16])
def test_random_solutions_for_every_size(size):
    model = Model(layouts.make_standard(size))
    sol = random_solution(model, random.Random(1), deadline=time.monotonic() + 30)
    assert sol is not None and valid_solution(model, sol)


@pytest.mark.parametrize(
    "rules",
    [["diagonal"], ["windoku"], ["anti_knight"], ["anti_king"], ["non_consecutive"], ["asterisk"], ["disjoint"]],
)
def test_global_rules_solvable(rules):
    p = layouts.make_standard(9)
    p.rules = rules
    model = Model(p)
    sol = random_solution(model, random.Random(2), deadline=time.monotonic() + 30)
    assert sol is not None and valid_solution(model, sol)
    if "diagonal" in rules:
        assert sorted(sol[p.index(i, i)] for i in range(9)) == list(range(1, 10))
    if "anti_knight" in rules:
        for cell in model.cells:
            r, c = p.rc(cell)
            for dr, dc in ((1, 2), (2, 1), (-1, 2), (-2, 1)):
                if p.is_active(r + dr, c + dc):
                    assert sol[cell] != sol[p.index(r + dr, c + dc)]
    if "non_consecutive" in rules:
        for cell in model.cells:
            r, c = p.rc(cell)
            if c + 1 < 9:
                assert abs(sol[cell] - sol[p.index(r, c + 1)]) != 1


def test_miracle_sudoku():
    """Anti-knight + anti-king + non-consecutive with two givens has exactly one solution."""
    p = layouts.make_standard(9)
    p.rules = ["anti_knight", "anti_king", "non_consecutive"]
    p.givens = {p.index(4, 2): 1, p.index(5, 6): 2}
    result = analyze(p, 60)
    assert result["state"] == "unique"


def test_samurai_solves():
    p = layouts.make_samurai()
    model = Model(p)
    sol, status = find_solution(model, random.Random(4), deadline=time.monotonic() + 60)
    assert status == "ok" and valid_solution(model, sol)


def test_impossible_rules_reported():
    p = layouts.make_standard(4)
    p.rules = ["anti_knight", "anti_king", "non_consecutive"]
    sol, status = find_solution(Model(p), random.Random(1), deadline=time.monotonic() + 20)
    assert sol is None and status == "impossible"


# ----- generator -------------------------------------------------------------------


@pytest.mark.parametrize("variant", list(VARIANTS))
def test_generated_variants_are_unique_and_valid(variant):
    result = generate({"kind": "standard", "size": 9, "variant": variant, "difficulty": "medium", "seed": 11, "time_limit": 30})
    p = Puzzle.from_dict(result["puzzle"])
    report = analyze(p, 30)
    assert report["state"] == "unique"
    assert report["solution"] == result["solution"]
    assert valid_solution(Model(p), result["solution"])
    if variant != "classic":
        assert p.has_clues()


@pytest.mark.parametrize("kind,size", [("standard", 4), ("standard", 6), ("standard", 8), ("standard", 12), ("jigsaw", 6), ("jigsaw", 9)])
def test_generated_layouts_unique(kind, size):
    result = generate({"kind": kind, "size": size, "variant": "classic", "difficulty": "medium", "seed": 3, "time_limit": 30})
    p = Puzzle.from_dict(result["puzzle"])
    assert analyze(p, 30)["state"] == "unique"


def test_generated_samurai_unique():
    result = generate({"kind": "samurai", "size": 9, "variant": "classic", "difficulty": "easy", "seed": 3, "time_limit": 60})
    p = Puzzle.from_dict(result["puzzle"])
    assert analyze(p, 60)["state"] == "unique"


@pytest.mark.parametrize("difficulty", ["easy", "medium", "hard"])
def test_difficulty_matches_rating(difficulty):
    result = generate({"kind": "standard", "size": 9, "variant": "classic", "difficulty": difficulty, "seed": 21, "time_limit": 30})
    assert result["rating"]["label"].lower() == difficulty


def test_generation_with_global_rules():
    result = generate(
        {"kind": "standard", "size": 9, "variant": "killer", "difficulty": "medium",
         "rules": ["diagonal", "anti_knight"], "seed": 5, "time_limit": 30}
    )
    p = Puzzle.from_dict(result["puzzle"])
    assert set(p.rules) == {"diagonal", "anti_knight"}
    assert analyze(p, 30)["state"] == "unique"


def test_unavailable_rules_are_dropped():
    result = generate({"kind": "standard", "size": 6, "variant": "classic", "rules": ["windoku", "diagonal"], "seed": 1})
    assert Puzzle.from_dict(result["puzzle"]).rules == ["diagonal"]


def test_generate_rejects_bad_input():
    with pytest.raises(ValueError):
        generate({"variant": "nope"})
    with pytest.raises(ValueError):
        generate({"kind": "samurai", "size": 6})


# ----- conflicts, hints, game ----------------------------------------------------


def test_find_conflicts_groups_and_clues():
    p = layouts.make_standard(9)
    p.cages = [[[0, 1], 3]]
    model = Model(p)
    values = [0] * 81
    values[0], values[8] = 5, 5  # same row
    assert find_conflicts(model, values) == {0, 8}
    values = [0] * 81
    values[0], values[1] = 4, 1  # cage sums to 5, not 3
    assert find_conflicts(model, values) == {0, 1}
    values[0], values[1] = 2, 1
    assert find_conflicts(model, values) == set()


def test_hint_finds_logical_step():
    p = classic_puzzle()
    model = Model(p)
    values = [p.givens.get(c, 0) for c in range(81)]
    hint = next_hint(model, values)
    assert hint and hint["kind"] in ("naked", "hidden")
    assert int(CLASSIC_SOLUTION[hint["cell"]]) == hint["digit"]


def test_hint_none_when_full():
    model = Model(layouts.make_standard(4))
    assert next_hint(model, [1] * 16) is None


def test_hint_reveals_when_logic_is_exhausted():
    p = layouts.make_standard(9)
    model = Model(p)
    solution = random_solution(model, random.Random(8))
    hint = next_hint(model, [0] * 81, solution)
    assert hint["kind"] == "reveal" and hint["digit"] == solution[hint["cell"]]


def test_direct_candidates_exclude_placed_digits():
    p = classic_puzzle()
    model = Model(p)
    values = [p.givens.get(c, 0) for c in range(81)]
    cand = direct_candidates(model, values)
    assert cand[2] & (1 << 4) == 0  # 5 already in row 1
    assert cand[2] & (1 << 3)  # 4 is the solution


def test_game_place_erase_undo_redo():
    p = classic_puzzle()
    game = Game(p, [int(ch) for ch in CLASSIC_SOLUTION])
    assert not game.place(0, 3)  # a given
    assert game.place(2, 4) and game.value(2) == 4
    assert game.place(2, 4) and game.value(2) == 0  # same digit toggles off
    assert game.undo() == [2] and game.value(2) == 4
    assert game.redo() == [2] and game.value(2) == 0
    assert game.undo() == [2] and game.undo() == [2]
    assert game.undo() == [] and not game.can_undo()


def test_game_notes_cleared_in_peers():
    p = classic_puzzle()
    game = Game(p)
    assert game.toggle_note(2, 4)
    assert game.toggle_note(3, 4)
    assert game.place(5, 4)  # same row as both
    assert game.notes[2] == 0 and game.notes[3] == 0
    game.undo()
    assert game.notes[2] == 1 << 3


def test_game_fill_notes_and_complete():
    p = classic_puzzle()
    game = Game(p, [int(ch) for ch in CLASSIC_SOLUTION])
    assert game.fill_notes()
    assert game.notes[2] & (1 << 3)
    assert not game.is_complete()
    game.fill_solution()
    assert game.is_complete() and not game.wrong_cells()
    assert game.digit_counts() == [9] * 9


def test_game_wrong_cells():
    p = classic_puzzle()
    game = Game(p, [int(ch) for ch in CLASSIC_SOLUTION])
    game.place(2, 1)
    assert game.wrong_cells() == {2}


def test_game_save_load():
    p = classic_puzzle()
    game = Game(p, [int(ch) for ch in CLASSIC_SOLUTION])
    game.place(2, 4)
    game.toggle_note(3, 6)
    clone = Game.from_dict(game.to_dict())
    assert clone.entries == game.entries and clone.notes == game.notes


# ----- editing -------------------------------------------------------------------


def test_editing_cage_rules():
    p = layouts.make_standard(9)
    assert editing.add_clue(p, "cage", [0, 1], 11) is None
    assert editing.add_clue(p, "cage", [1, 2], 5)  # overlaps
    assert editing.add_clue(p, "cage", [3, 4], 40)  # impossible sum
    assert editing.add_clue(p, "cage", [3, 4]) == "Enter the cage sum."


def test_editing_paths_and_dots():
    p = layouts.make_standard(9)
    assert editing.add_clue(p, "thermo", [0, 1, 11]) is None  # diagonal step allowed
    assert editing.add_clue(p, "thermo", [0, 5])  # not adjacent
    assert editing.add_clue(p, "white_dot", [0, 1]) is None
    assert editing.add_clue(p, "black_dot", [1, 0]) is None  # replaces the previous dot
    assert p.dots == [[0, 1, "black"]]
    assert editing.add_clue(p, "white_dot", [0, 10])  # diagonal is not allowed for dots
    assert editing.add_clue(p, "renban", [20, 21, 22]) is None
    assert editing.add_clue(p, "whisper", [30, 39]) is None
    assert editing.add_clue(p, "less", [40, 41]) is None


def test_editing_parity_and_given_interaction():
    p = layouts.make_standard(9)
    assert editing.set_given(p, 0, 3) is None
    assert editing.add_clue(p, "even", [0])  # conflicts with the given 3
    assert editing.add_clue(p, "odd", [0]) is None
    assert editing.set_given(p, 0, 4)  # now violates the parity mark
    assert editing.set_given(p, 0, 0) is None and 0 not in p.givens


def test_editing_remove_clues():
    p = layouts.make_standard(9)
    editing.add_clue(p, "cage", [0, 1], 5)
    editing.add_clue(p, "odd", [0])
    editing.add_clue(p, "thermo", [10, 11])
    assert editing.remove_clues_at(p, [0]) == 2
    assert p.thermos == [[10, 11]]


def test_rate_flags_invalid_puzzles():
    assert rate(layouts.make_standard(9))["label"] == "Multiple solutions"
    bad = classic_puzzle()
    bad.givens[2] = 5
    assert rate(bad)["label"] == "No solution"
