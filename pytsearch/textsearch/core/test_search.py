from textsearch.core.search import (
    InvalidPattern,
    SearchOptions,
    SortKey,
    search_lines,
    split_lines,
)


SAMPLE = [
    "The quick brown fox",
    "jumps over the lazy dog",
    "FOX and Fox and fox",
    "nothing here",
    "a fox in a box",
]


def test_plain_case_insensitive_default():
    results = search_lines(SAMPLE, "fox", SearchOptions())
    assert [r.line_number for r in results] == [1, 3, 5]


def test_case_sensitive():
    opts = SearchOptions(case_sensitive=True)
    results = search_lines(SAMPLE, "fox", opts)
    # line 3 "FOX and Fox and fox" contains one lowercase "fox" too
    assert [r.line_number for r in results] == [1, 3, 5]


def test_whole_word():
    opts = SearchOptions(whole_word=True)
    results = search_lines(["foxed", "a fox here"], "fox", opts)
    assert [r.line_number for r in results] == [2]


def test_match_count_per_line():
    results = search_lines(SAMPLE, "fox", SearchOptions())
    line3 = next(r for r in results if r.line_number == 3)
    assert line3.match_count == 3


def test_regex_mode():
    opts = SearchOptions(use_regex=True)
    results = search_lines(SAMPLE, r"\bf\w+x\b", opts)
    assert [r.line_number for r in results] == [1, 3, 5]


def test_invalid_regex_raises():
    opts = SearchOptions(use_regex=True)
    try:
        search_lines(SAMPLE, "(unclosed", opts)
        assert False, "expected InvalidPattern"
    except InvalidPattern:
        pass


def test_empty_query_returns_empty():
    assert search_lines(SAMPLE, "", SearchOptions()) == []


def test_sort_by_line_length():
    opts = SearchOptions(sort_key=SortKey.LINE_LENGTH)
    results = search_lines(SAMPLE, "fox", opts)
    lengths = [len(r.line_text) for r in results]
    assert lengths == sorted(lengths)


def test_sort_by_match_count_descending():
    opts = SearchOptions(sort_key=SortKey.MATCH_COUNT, sort_descending=True)
    results = search_lines(SAMPLE, "fox", opts)
    counts = [r.match_count for r in results]
    assert counts == sorted(counts, reverse=True)


def test_sort_alphabetical():
    opts = SearchOptions(sort_key=SortKey.ALPHABETICAL)
    results = search_lines(SAMPLE, "fox", opts)
    texts = [r.line_text.lower() for r in results]
    assert texts == sorted(texts)


def test_split_lines_empty():
    assert split_lines("") == []


def test_split_lines_basic():
    assert split_lines("a\nb\nc") == ["a", "b", "c"]


def test_match_spans_positions():
    results = search_lines(["a fox fox"], "fox", SearchOptions())
    assert results[0].match_spans == ((2, 5), (6, 9))
