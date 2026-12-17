"""Regex evaluation, isolated in a child process so a catastrophic pattern can be aborted.

Python's re module cannot be interrupted, so a pattern such as (a+)+$ on a long
input would freeze a thread forever. SafeMatcher keeps one long-lived worker
process and kills it when a request exceeds the timeout. No Qt imports.
"""
from __future__ import annotations

import multiprocessing as mp
import re
import threading
from dataclasses import dataclass, field

MAX_MATCHES = 2000
FLAGS = {"i": re.IGNORECASE, "m": re.MULTILINE, "s": re.DOTALL, "x": re.VERBOSE, "a": re.ASCII}


@dataclass
class Match:
    start: int
    end: int
    groups: list  # [(group name or None, captured text or None), ...]


@dataclass
class Result:
    matches: list[Match] = field(default_factory=list)
    replaced: str | None = None
    error: str = ""
    timed_out: bool = False
    truncated: bool = False


def evaluate(pattern: str, letters: str = "", text: str = "", repl: str | None = None) -> Result:
    """Run a pattern directly in this process. Use SafeMatcher for untrusted patterns."""
    result = Result()
    if not pattern:
        return result
    flags = 0
    for ch in letters:
        flags |= FLAGS.get(ch, 0)
    try:
        rx = re.compile(pattern, flags)
    except re.error as exc:
        result.error = str(exc)
        return result

    names = {index: name for name, index in rx.groupindex.items()}
    for i, m in enumerate(rx.finditer(text)):
        if i >= MAX_MATCHES:
            result.truncated = True
            break
        groups = [(names.get(g), m.group(g)) for g in range(1, rx.groups + 1)]
        result.matches.append(Match(m.start(), m.end(), groups))
    if repl is not None:
        try:
            result.replaced = rx.sub(repl, text)
        except (re.error, IndexError) as exc:
            result.error = f"Replacement: {exc}"
    return result


def _serve(conn) -> None:
    while True:
        try:
            request = conn.recv()
        except (EOFError, OSError):
            return
        if request is None:
            return
        conn.send(evaluate(*request))


class SafeMatcher:
    """Evaluates patterns in a child process; kills it if a request times out."""

    def __init__(self, timeout: float = 2.0) -> None:
        self._ctx = mp.get_context("spawn")
        self._timeout = timeout
        self._lock = threading.Lock()
        self._proc = None
        self._conn = None
        self._closed = False

    def _ensure(self) -> None:
        if self._proc is None or not self._proc.is_alive():
            parent, child = self._ctx.Pipe()
            self._proc = self._ctx.Process(target=_serve, args=(child,), daemon=True)
            self._proc.start()
            child.close()
            self._conn = parent

    def _kill(self) -> None:
        if self._proc is not None:
            self._proc.kill()
            self._proc.join(1)
        if self._conn is not None:
            self._conn.close()
        self._proc = self._conn = None

    def run(self, pattern: str, letters: str = "", text: str = "", repl: str | None = None) -> Result:
        with self._lock:
            if self._closed:
                return Result(error="Matcher is closed.")
            try:
                self._ensure()
                self._conn.send((pattern, letters, text, repl))
                if self._conn.poll(self._timeout):
                    return self._conn.recv()
            except (EOFError, OSError):
                self._kill()
                return Result(error="Matching process stopped unexpectedly.")
            self._kill()
            return Result(timed_out=True)

    def close(self) -> None:
        """Safe to call from another thread; unblocks a run() in progress."""
        self._closed = True
        proc = self._proc
        if proc is not None and proc.is_alive():
            proc.kill()
