"""Propagation engine and backtracking search over a Model. No Qt imports.

Levels of propagation:
  0  naked singles, hidden singles and all clue arithmetic (cages, arrows, lines, dots)
  1  level 0 plus naked pairs/triples and pointing/claiming between groups
"""

from __future__ import annotations

import time
from collections import deque
from itertools import combinations
from random import Random

from .constraints import bits
from .model import Model


class SearchAbort(Exception):
    pass


class SearchTimeout(SearchAbort):
    pass


class SearchLimit(SearchAbort):
    pass


class Engine:
    def __init__(self, model: Model):
        self.model = model
        self.nodes = 0

    # ----- propagation ------------------------------------------------------

    def propagate(self, dom: list[int], dirty, level: int = 0) -> bool:
        """Narrow ``dom`` in place. False means a contradiction was found."""
        if not self._basic(dom, list(dirty)):
            return False
        if level >= 1:
            while True:
                changed: list[int] = []
                if not self._advanced(dom, changed):
                    return False
                if not changed:
                    return True
                if not self._basic(dom, changed):
                    return False
        return True

    def _basic(self, dom: list[int], dirty: list[int]) -> bool:
        model = self.model
        groups = model.groups
        cell_groups = model.cell_groups
        constraints = model.constraints
        cell_cons = model.cell_cons
        queue = deque(dirty)
        queued = set(dirty)
        while queue:
            c = queue.popleft()
            queued.discard(c)
            m = dom[c]
            if not m:
                return False
            if not (m & (m - 1)):
                for gi in cell_groups[c]:
                    for o in groups[gi].cells:
                        if o != c:
                            dm = dom[o]
                            if dm & m:
                                nm = dm & ~m
                                if not nm:
                                    return False
                                dom[o] = nm
                                if o not in queued:
                                    queued.add(o)
                                    queue.append(o)
            for gi in cell_groups[c]:
                g = groups[gi]
                if g.full and not self._hidden(g.cells, dom, queue, queued):
                    return False
            for ci in cell_cons[c]:
                out: list[int] = []
                if not constraints[ci].propagate(dom, out):
                    return False
                for o in out:
                    if o not in queued:
                        queued.add(o)
                        queue.append(o)
        return True

    def _hidden(self, cells, dom, queue, queued) -> bool:
        once = 0
        twice = 0
        for c in cells:
            m = dom[c]
            twice |= once & m
            once |= m
        if once != self.model.full:
            return False
        unique = once & ~twice
        if unique:
            for c in cells:
                m = dom[c] & unique
                if m:
                    if m & (m - 1):
                        return False
                    if dom[c] != m:
                        dom[c] = m
                        if c not in queued:
                            queued.add(c)
                            queue.append(c)
        return True

    def _advanced(self, dom: list[int], changed: list[int]) -> bool:
        model = self.model
        groups = model.groups
        cell_groups = model.cell_groups
        # Naked pairs and triples inside any all-different group
        for g in groups:
            if len(g.cells) < 5:
                continue
            open_cells = [c for c in g.cells if 1 < dom[c].bit_count() <= 3]
            if len(open_cells) < 2:
                continue
            for size in (2, 3):
                if len(open_cells) < size:
                    break
                for combo in combinations(open_cells, size):
                    union = 0
                    for c in combo:
                        union |= dom[c]
                    if union.bit_count() != size:
                        continue
                    for o in g.cells:
                        if o in combo:
                            continue
                        nm = dom[o] & ~union
                        if nm != dom[o]:
                            if not nm:
                                return False
                            dom[o] = nm
                            changed.append(o)
        # Pointing / claiming: a digit confined to cells shared with another group
        for g in groups:
            if not g.full:
                continue
            for d in range(1, model.n + 1):
                bit = 1 << (d - 1)
                where = [c for c in g.cells if dom[c] & bit]
                if len(where) < 2:
                    continue
                first = where[0]
                for gi in cell_groups[first]:
                    other = groups[gi]
                    if other is g:
                        continue
                    members = set(other.cells)
                    if all(c in members for c in where):
                        inside = set(g.cells)
                        for o in other.cells:
                            if o not in inside and dom[o] & bit:
                                nm = dom[o] & ~bit
                                if not nm:
                                    return False
                                dom[o] = nm
                                changed.append(o)
        return True

    # ----- helpers ----------------------------------------------------------

    def is_solved(self, dom: list[int]) -> bool:
        return all(dom[c] and not (dom[c] & (dom[c] - 1)) for c in self.model.cells)

    def values_of(self, dom: list[int]) -> list[int]:
        return [dom[c].bit_length() if dom[c] and not (dom[c] & (dom[c] - 1)) else 0 for c in range(len(dom))]

    # ----- search -----------------------------------------------------------

    def search(
        self,
        dom: list[int],
        limit: int = 2,
        level: int = 0,
        rng: Random | None = None,
        deadline: float | None = None,
        node_limit: int | None = None,
    ) -> tuple[list[list[int]], str]:
        """Find up to ``limit`` solutions.

        Returns (solutions, status). status is "complete" when the whole space was
        explored or ``limit`` was reached, "timeout" or "limit" when search was cut short.
        Each solution is a list of digit values per cell (0 for inactive cells).
        """
        cells = self.model.cells
        solutions: list[list[int]] = []
        self.nodes = 0
        start = list(dom)
        if not self.propagate(start, cells, level):
            return solutions, "complete"

        def rec(state: list[int]) -> bool:
            self.nodes += 1
            if node_limit is not None and self.nodes > node_limit:
                raise SearchLimit()
            if deadline is not None and (self.nodes & 15) == 0 and time.monotonic() > deadline:
                raise SearchTimeout()
            best = -1
            best_count = 99
            for c in cells:
                m = state[c]
                if m & (m - 1):
                    count = m.bit_count()
                    if count < best_count:
                        best, best_count = c, count
                        if count == 2:
                            break
            if best < 0:
                solutions.append(self.values_of(state))
                return len(solutions) >= limit
            options = list(bits(state[best]))
            if rng is not None:
                rng.shuffle(options)
            for d in options:
                nxt = state.copy()
                nxt[best] = 1 << (d - 1)
                if self.propagate(nxt, (best,), level) and rec(nxt):
                    return True
            return False

        try:
            rec(start)
        except SearchTimeout:
            return solutions, "timeout"
        except SearchLimit:
            return solutions, "limit"
        return solutions, "complete"

    def solve_by_logic(self, dom: list[int], level: int) -> tuple[bool, list[int]]:
        """Propagation only. Returns (fully solved, resulting domains)."""
        work = list(dom)
        if not self.propagate(work, self.model.cells, level):
            return False, work
        return self.is_solved(work), work


def find_solution(
    model: Model,
    rng: Random,
    deadline: float | None = None,
    values: dict[int, int] | None = None,
) -> tuple[list[int] | None, str]:
    """A random complete solution found with randomised restarts.

    Returns (solution, status) with status "ok", "impossible" (search space exhausted)
    or "timeout".
    """
    engine = Engine(model)
    dom = model.initial_domains(values)
    budget = float(max(120, 2 * len(model.cells)))
    while True:
        solutions, status = engine.search(
            dom, limit=1, level=0, rng=rng, deadline=deadline, node_limit=int(budget)
        )
        if solutions:
            return solutions[0], "ok"
        if status == "complete":
            return None, "impossible"
        if status == "timeout" or (deadline is not None and time.monotonic() > deadline):
            return None, "timeout"
        budget *= 1.03


def random_solution(
    model: Model,
    rng: Random,
    deadline: float | None = None,
    values: dict[int, int] | None = None,
) -> list[int] | None:
    return find_solution(model, rng, deadline, values)[0]
