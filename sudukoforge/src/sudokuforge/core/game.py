"""Play state: entries, pencil notes, undo/redo, validation. No Qt imports."""

from __future__ import annotations

from typing import Any

from .analysis import find_conflicts
from .hints import direct_candidates, next_hint
from .model import Model
from .puzzle import Puzzle

Change = tuple[int, int, int, int, int]  # cell, old entry, old notes, new entry, new notes


class Game:
    def __init__(self, puzzle: Puzzle, solution: list[int] | None = None):
        self.puzzle = puzzle
        self.model = Model(puzzle)
        self.solution = solution
        total = puzzle.cell_count
        self.entries = [0] * total
        self.notes = [0] * total
        self._undo: list[list[Change]] = []
        self._redo: list[list[Change]] = []

    # ----- queries ----------------------------------------------------------

    def is_given(self, cell: int) -> bool:
        return cell in self.puzzle.givens

    def value(self, cell: int) -> int:
        return self.puzzle.givens.get(cell) or self.entries[cell]

    def values(self) -> list[int]:
        return [self.value(c) for c in range(self.puzzle.cell_count)]

    def conflicts(self) -> set[int]:
        return find_conflicts(self.model, self.values())

    def is_full(self) -> bool:
        return all(self.value(c) for c in self.model.cells)

    def is_complete(self) -> bool:
        """Every cell filled and no rule broken."""
        return self.is_full() and not self.conflicts()

    def digit_counts(self) -> list[int]:
        """Index d - 1 holds how many times digit d is placed."""
        counts = [0] * self.model.n
        for c in self.model.cells:
            d = self.value(c)
            if d:
                counts[d - 1] += 1
        return counts

    def wrong_cells(self) -> set[int]:
        """Entries that differ from the stored solution (empty set when none is known)."""
        if self.solution is None:
            return set()
        return {c for c in self.model.cells if self.entries[c] and self.entries[c] != self.solution[c]}

    def hint(self) -> dict[str, Any] | None:
        return next_hint(self.model, self.values(), self.solution)

    # ----- history ----------------------------------------------------------

    def _apply(self, changes: list[Change]) -> bool:
        changes = [ch for ch in changes if (ch[1], ch[2]) != (ch[3], ch[4])]
        if not changes:
            return False
        for cell, _oe, _on, ne, nn in changes:
            self.entries[cell] = ne
            self.notes[cell] = nn
        self._undo.append(changes)
        self._redo.clear()
        return True

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> list[int]:
        if not self._undo:
            return []
        changes = self._undo.pop()
        for cell, oe, on, _ne, _nn in changes:
            self.entries[cell] = oe
            self.notes[cell] = on
        self._redo.append(changes)
        return [ch[0] for ch in changes]

    def redo(self) -> list[int]:
        if not self._redo:
            return []
        changes = self._redo.pop()
        for cell, _oe, _on, ne, nn in changes:
            self.entries[cell] = ne
            self.notes[cell] = nn
        self._undo.append(changes)
        return [ch[0] for ch in changes]

    # ----- moves ------------------------------------------------------------

    def place(self, cell: int, digit: int) -> bool:
        """Place a digit; placing the same digit again erases it. Returns True when state changed."""
        if self.is_given(cell) or not self.puzzle.active[cell]:
            return False
        if not 1 <= digit <= self.model.n:
            return False
        old_e, old_n = self.entries[cell], self.notes[cell]
        if old_e == digit:
            return self._apply([(cell, old_e, old_n, 0, old_n)])
        changes: list[Change] = [(cell, old_e, old_n, digit, 0)]
        bit = 1 << (digit - 1)
        for peer in self.model.peer_sets[cell]:
            if self.notes[peer] & bit:
                changes.append((peer, self.entries[peer], self.notes[peer], self.entries[peer], self.notes[peer] & ~bit))
        return self._apply(changes)

    def toggle_note(self, cell: int, digit: int) -> bool:
        if self.is_given(cell) or self.entries[cell] or not self.puzzle.active[cell]:
            return False
        if not 1 <= digit <= self.model.n:
            return False
        old = self.notes[cell]
        return self._apply([(cell, 0, old, 0, old ^ (1 << (digit - 1)))])

    def erase(self, cell: int) -> bool:
        if self.is_given(cell) or not self.puzzle.active[cell]:
            return False
        e, n = self.entries[cell], self.notes[cell]
        return self._apply([(cell, e, n, 0, 0)])

    def fill_notes(self) -> bool:
        """Fill every empty cell's notes with its direct candidates."""
        cand = direct_candidates(self.model, self.values())
        changes: list[Change] = []
        for c in self.model.cells:
            if not self.value(c):
                changes.append((c, 0, self.notes[c], 0, cand[c]))
        return self._apply(changes)

    def clear_all_notes(self) -> bool:
        return self._apply([(c, self.entries[c], self.notes[c], self.entries[c], 0) for c in self.model.cells if self.notes[c]])

    def restart(self) -> None:
        total = self.puzzle.cell_count
        self.entries = [0] * total
        self.notes = [0] * total
        self._undo.clear()
        self._redo.clear()

    def fill_solution(self) -> bool:
        if self.solution is None:
            return False
        changes: list[Change] = []
        for c in self.model.cells:
            if not self.is_given(c):
                changes.append((c, self.entries[c], self.notes[c], self.solution[c], 0))
        return self._apply(changes)

    # ----- persistence ------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "puzzle": self.puzzle.to_dict(),
            "solution": self.solution,
            "entries": self.entries,
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Game":
        puzzle = Puzzle.from_dict(data["puzzle"])
        game = cls(puzzle, data.get("solution"))
        total = puzzle.cell_count
        entries = list(data.get("entries", []))
        notes = list(data.get("notes", []))
        if len(entries) == total and len(notes) == total:
            game.entries = [int(e) if puzzle.active[i] and i not in puzzle.givens else 0 for i, e in enumerate(entries)]
            game.notes = [int(n) if puzzle.active[i] else 0 for i, n in enumerate(notes)]
        return game
