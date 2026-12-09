"""Pure-Python text search engine. No Qt imports. Testable with plain pytest."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum


class SortKey(str, Enum):
    LINE_NUMBER = "line_number"
    LINE_LENGTH = "line_length"
    MATCH_COUNT = "match_count"
    ALPHABETICAL = "alphabetical"


@dataclass(frozen=True)
class SearchOptions:
    case_sensitive: bool = False
    whole_word: bool = False
    use_regex: bool = False
    sort_key: SortKey = SortKey.LINE_NUMBER
    sort_descending: bool = False


@dataclass(frozen=True)
class MatchResult:
    line_number: int
    line_text: str
    match_count: int
    match_spans: tuple[tuple[int, int], ...]


class InvalidPattern(ValueError):
    """Raised when a regex pattern fails to compile."""


def compile_pattern(query: str, options: SearchOptions) -> re.Pattern:
    if not options.use_regex:
        pattern_text = re.escape(query)
    else:
        pattern_text = query

    if options.whole_word:
        pattern_text = rf"\b(?:{pattern_text})\b"

    flags = 0 if options.case_sensitive else re.IGNORECASE

    try:
        return re.compile(pattern_text, flags)
    except re.error as exc:
        raise InvalidPattern(str(exc)) from exc


def search_lines(lines: list[str], query: str, options: SearchOptions) -> list[MatchResult]:
    """Search each line for query under the given options. Returns only matching lines."""
    if not query:
        return []

    pattern = compile_pattern(query, options)
    results: list[MatchResult] = []

    for i, line in enumerate(lines, start=1):
        spans = tuple((m.start(), m.end()) for m in pattern.finditer(line))
        if spans:
            results.append(
                MatchResult(
                    line_number=i,
                    line_text=line,
                    match_count=len(spans),
                    match_spans=spans,
                )
            )

    return sort_results(results, options.sort_key, options.sort_descending)


def sort_results(
    results: list[MatchResult], sort_key: SortKey, descending: bool
) -> list[MatchResult]:
    key_fns = {
        SortKey.LINE_NUMBER: lambda r: r.line_number,
        SortKey.LINE_LENGTH: lambda r: len(r.line_text),
        SortKey.MATCH_COUNT: lambda r: r.match_count,
        SortKey.ALPHABETICAL: lambda r: r.line_text.lower(),
    }
    key_fn = key_fns[sort_key]
    return sorted(results, key=key_fn, reverse=descending)


def split_lines(text: str) -> list[str]:
    """Split text into lines without losing a trailing non-newline-terminated line."""
    if text == "":
        return []
    return text.splitlines()
