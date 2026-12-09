

# Sudoku Forge

A desktop Sudoku generator, player, editor and solver built with PyQt6. The solver is a
generic constraint-propagation engine (bitmask domains, hidden/naked singles, pairs and
triples, pointing/claiming, exact arc consistency for clues) with backtracking search, so a
new variant only needs a new constraint, not a new solver.

## Run

    pip install -r requirements.txt
    python run.py             # starts the application, nothing else to install
    python run.py --check     # quick self-test of the solver and generator (no window, no PyQt6 needed)

`run.py` sits in the project root and adds `src/` to the import path itself, so it works from any
working directory. `python -m sudokuforge` (from `src/`) and `pip install -e .` also work.

Tests: `pip install -e .[test] && pytest` (UI tests run on the offscreen Qt platform).

## Layouts

| Layout   | Sizes                                    |
|----------|------------------------------------------|
| Standard | 4x4, 6x6, 8x8, 9x9, 12x12, 16x16         |
| Jigsaw   | the same sizes, irregular connected regions |
| Samurai  | five overlapping 9x9 grids (21x21)       |

## Variants (clue families)

Killer cages, thermometers, arrows, Kropki dots (white and black), greater-than signs,
Renban lines, German whisper lines, even/odd cells, and a mixed mode.

## Extra rules (combine freely)

Diagonal (X), Windoku, anti-knight, anti-king, non-consecutive, disjoint groups, asterisk.
Rules that make no sense for a layout are hidden automatically.

Every combination is a real constraint model: for example anti-knight + anti-king +
non-consecutive on 9x9 is the "Miracle" puzzle, and the engine solves it from two givens.

## Play

* Click or drag to select, Ctrl/Shift-click to add cells. Arrow keys move, Shift extends.
* Digits 1-9, then A-G for larger grids. Backspace or 0 erases. Space toggles pencil notes.
* Ctrl+Z / Ctrl+Y undo and redo.
* Hint explains the simplest next deduction (naked single, hidden single, clue logic, pairs and
  intersections) and places it when pressed a second time. When no logical step exists it says
  so and reveals one cell from the solution.
* Check marks entries that differ from the solution; rule violations are always shown in red.
* Difficulty is a measured rating, not a label: Easy needs singles and clue arithmetic, Medium
  needs pairs or intersections, Hard needs a little guessing, Expert needs more. The generator
  keeps carving until the rating matches the request or the time limit is reached, and the
  status line reports the actual rating.

## Editor and solver

Create a blank grid of any layout, type givens, add clues from a selection (cages with a sum,
thermometers, arrows with the circle first, dots, inequalities, lines, even/odd), import or
copy givens as text, define jigsaw regions from text, then press Solve. The result says whether
the solution is unique, shows it as an overlay, and rates the puzzle. "Play this" starts a game
with your puzzle.

Puzzles save to `.sudoku.json` files. The last game is restored on start.

## Layout of the code

    src/sudokuforge/core/   no Qt: puzzle model, layouts, constraints, engine, generator, hints, game
    src/sudokuforge/ui/     kit (theme, widgets, workers) plus board.py, forms.py, main_window.py

Generation and solving run in a separate process (`run_process`) so the window never freezes.
A running job cannot be cancelled, so every job has its own time limit.

## Notes and limits

* Kropki dots mark only pairs that satisfy the relation; a missing dot does not forbid it.
* Sandwich, little-killer and similar clue types are not implemented.
* Samurai puzzles are generated in about one to two seconds; 16x16 and hard/expert levels can
  take longer, up to the time limit.
