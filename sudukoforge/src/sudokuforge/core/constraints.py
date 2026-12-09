"""Constraint propagators over bitmask domains. No Qt imports.

A domain is an int where bit ``d - 1`` is set when digit ``d`` is still possible.
Every propagator exposes ``cells`` and ``propagate(dom, out) -> bool``. It narrows
``dom`` in place, appends the index of every changed cell to ``out`` and returns
False when a domain becomes empty (contradiction).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Callable


def bits(mask: int):
    """Yield the digit values (1-based) present in a domain mask, ascending."""
    while mask:
        low = mask & -mask
        yield low.bit_length()
        mask ^= low


def digits_mask(first: int, last: int) -> int:
    """Mask with digits first..last (inclusive) set."""
    if last < first:
        return 0
    return ((1 << (last - first + 1)) - 1) << (first - 1)


class Binary:
    """Arbitrary relation between two cells, enforced with arc consistency."""

    __slots__ = ("a", "b", "cells", "fwd", "bwd")

    def __init__(self, a: int, b: int, n: int, relation: Callable[[int, int], bool]):
        self.a = a
        self.b = b
        self.cells = (a, b)
        fwd = [0] * n  # fwd[i] = mask of b digits compatible with a == i + 1
        bwd = [0] * n
        for x in range(1, n + 1):
            for y in range(1, n + 1):
                if relation(x, y):
                    fwd[x - 1] |= 1 << (y - 1)
                    bwd[y - 1] |= 1 << (x - 1)
        self.fwd = fwd
        self.bwd = bwd

    def propagate(self, dom: list[int], out: list[int]) -> bool:
        a, b = self.a, self.b
        da, db = dom[a], dom[b]
        support = 0
        m = da
        while m:
            low = m & -m
            support |= self.fwd[low.bit_length() - 1]
            m ^= low
        nb = db & support
        if nb != db:
            if not nb:
                return False
            dom[b] = db = nb
            out.append(b)
        support = 0
        m = db
        while m:
            low = m & -m
            support |= self.bwd[low.bit_length() - 1]
            m ^= low
        na = da & support
        if na != da:
            if not na:
                return False
            dom[a] = na
            out.append(a)
        return True


@lru_cache(maxsize=1 << 17)
def _cage_support(doms: tuple[int, ...], total: int) -> tuple[int, ...] | None:
    """Per-cell masks of digits that occur in some all-different assignment with the given sum."""
    k = len(doms)
    smin = [0] * (k + 1)
    smax = [0] * (k + 1)
    for i in range(k - 1, -1, -1):
        smin[i] = smin[i + 1] + (doms[i] & -doms[i]).bit_length()
        smax[i] = smax[i + 1] + doms[i].bit_length()
    feasible: dict[tuple[int, int, int], bool] = {}

    def can_fill(i: int, used: int, rem: int) -> bool:
        if i == k:
            return rem == 0
        key = (i, used, rem)
        known = feasible.get(key)
        if known is not None:
            return known
        result = False
        m = doms[i] & ~used
        lo = rem - smax[i + 1]
        hi = rem - smin[i + 1]
        while m:
            low = m & -m
            d = low.bit_length()
            m ^= low
            if d < lo:
                continue
            if d > hi:
                break
            if can_fill(i + 1, used | low, rem - d):
                result = True
                break
        feasible[key] = result
        return result

    if not can_fill(0, 0, total):
        return None
    support = [0] * k
    layer = {(0, total)}
    for i in range(k):
        nxt: set[tuple[int, int]] = set()
        for used, rem in layer:
            m = doms[i] & ~used
            while m:
                low = m & -m
                d = low.bit_length()
                m ^= low
                if can_fill(i + 1, used | low, rem - d):
                    support[i] |= low
                    nxt.add((used | low, rem - d))
        layer = nxt
    return tuple(support)


class CageSum:
    """Killer cage: cells are all different and add up to ``total``."""

    __slots__ = ("cells", "total")

    def __init__(self, cells: list[int], total: int):
        self.cells = tuple(cells)
        self.total = total

    def propagate(self, dom: list[int], out: list[int]) -> bool:
        cells = self.cells
        doms = tuple(dom[c] for c in cells)
        result = _cage_support(doms, self.total)
        if result is None:
            return False
        for c, old, new in zip(cells, doms, result):
            if new != old:
                dom[c] = new
                out.append(c)
        return True


class ArrowSum:
    """Arrow: the circle cell equals the sum of the arrow cells (exact path DP)."""

    __slots__ = ("circle", "arrow", "cells", "limit")

    def __init__(self, circle: int, arrow: list[int], n: int):
        self.circle = circle
        self.arrow = tuple(arrow)
        self.cells = (circle,) + self.arrow
        self.limit = (1 << (n + 1)) - 1  # bit s <-> sum s, up to n

    def propagate(self, dom: list[int], out: list[int]) -> bool:
        arrow = self.arrow
        length = len(arrow)
        forward = [1]
        for c in arrow:
            acc = 0
            prev = forward[-1]
            for d in bits(dom[c]):
                acc |= prev << d
            acc &= self.limit
            if not acc:
                return False
            forward.append(acc)
        target = forward[length] & (dom[self.circle] << 1)
        if not target:
            return False
        backward = target
        new_doms = [0] * length
        for k in range(length, 0, -1):
            c = arrow[k - 1]
            nd = 0
            prev_sums = 0
            for d in bits(dom[c]):
                if (forward[k - 1] << d) & backward:
                    nd |= 1 << (d - 1)
                    prev_sums |= (backward >> d) & forward[k - 1]
            if not nd:
                return False
            new_doms[k - 1] = nd
            backward = prev_sums
        for c, nd in zip(arrow, new_doms):
            if nd != dom[c]:
                dom[c] = nd
                out.append(c)
        circle_new = target >> 1
        if circle_new != dom[self.circle]:
            dom[self.circle] = circle_new
            out.append(self.circle)
        return True


class Renban:
    """Line whose cells hold a set of consecutive digits in any order."""

    __slots__ = ("cells", "n")

    def __init__(self, cells: list[int], n: int):
        self.cells = tuple(cells)
        self.n = n

    def propagate(self, dom: list[int], out: list[int]) -> bool:
        cells = self.cells
        length = len(cells)
        allowed = 0
        for start in range(1, self.n - length + 2):
            window = digits_mask(start, start + length - 1)
            union = 0
            for c in cells:
                x = dom[c] & window
                if not x:
                    union = -1
                    break
                union |= x
            if union == window:
                allowed |= window
        if not allowed:
            return False
        for c in cells:
            nd = dom[c] & allowed
            if nd != dom[c]:
                if not nd:
                    return False
                dom[c] = nd
                out.append(c)
        return True
