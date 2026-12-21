import time
from pathlib import Path

import pytest

from clipvault.core.history import ClipHistory, MAX_ENTRY_CHARS, new_entry


def test_new_entry_basic():
    e = new_entry("hello")
    assert e.text == "hello"
    assert e.pinned is False
    assert e.id


def test_add_returns_entry():
    h = ClipHistory()
    e = h.add("hello")
    assert e is not None
    assert e.text == "hello"
    assert len(h) == 1


def test_add_rejects_empty():
    h = ClipHistory()
    assert h.add("") is None
    assert h.add("   ") is None
    assert len(h) == 0


def test_add_dedups_against_most_recent():
    h = ClipHistory()
    h.add("same")
    result = h.add("same")
    assert result is None
    assert len(h) == 1


def test_add_allows_repeat_after_other_copies():
    h = ClipHistory()
    h.add("a")
    h.add("b")
    result = h.add("a")
    assert result is not None
    assert len(h) == 3


def test_add_truncates_oversized_text():
    h = ClipHistory()
    huge = "x" * (MAX_ENTRY_CHARS + 500)
    e = h.add(huge)
    assert e is not None
    assert len(e.text) == MAX_ENTRY_CHARS


def test_newest_first_order():
    h = ClipHistory()
    h.add("first")
    h.add("second")
    h.add("third")
    texts = [e.text for e in h.all()]
    assert texts == ["third", "second", "first"]


def test_remove():
    h = ClipHistory()
    e = h.add("x")
    assert h.remove(e.id) is True
    assert len(h) == 0
    assert h.remove("nonexistent") is False


def test_toggle_pin():
    h = ClipHistory()
    e = h.add("x")
    pinned = h.toggle_pin(e.id)
    assert pinned.pinned is True
    assert pinned.pinned_at is not None

    unpinned = h.toggle_pin(e.id)
    assert unpinned.pinned is False
    assert unpinned.pinned_at is None


def test_toggle_pin_missing_id():
    h = ClipHistory()
    assert h.toggle_pin("nope") is None


def test_set_label():
    h = ClipHistory()
    e = h.add("x")
    result = h.set_label(e.id, "  My Snippet  ")
    assert result.label == "My Snippet"


def test_pinned_and_unpinned_split():
    h = ClipHistory()
    a = h.add("a")
    h.add("b")
    h.toggle_pin(a.id)
    assert [e.text for e in h.pinned()] == ["a"]
    assert [e.text for e in h.unpinned()] == ["b"]


def test_clear_unpinned_keeps_pinned():
    h = ClipHistory()
    a = h.add("a")
    h.add("b")
    h.add("c")
    h.toggle_pin(a.id)
    removed = h.clear_unpinned()
    assert removed == 2
    assert len(h) == 1
    assert h.all()[0].text == "a"


def test_clear_all():
    h = ClipHistory()
    h.add("a")
    h.add("b")
    removed = h.clear_all()
    assert removed == 2
    assert len(h) == 0


def test_search_matches_text():
    h = ClipHistory()
    h.add("hello world")
    h.add("goodbye")
    results = h.search("hello")
    assert len(results) == 1
    assert results[0].text == "hello world"


def test_search_matches_label():
    h = ClipHistory()
    e = h.add("some text")
    h.set_label(e.id, "important-token")
    results = h.search("important")
    assert len(results) == 1


def test_search_empty_query_returns_all():
    h = ClipHistory()
    h.add("a")
    h.add("b")
    assert len(h.search("")) == 2
    assert len(h.search("   ")) == 2


def test_enforce_limit_drops_oldest_unpinned():
    h = ClipHistory(max_unpinned=3)
    for i in range(5):
        h.add(f"item-{i}")
    assert len(h) == 3
    texts = [e.text for e in h.all()]
    assert texts == ["item-4", "item-3", "item-2"]


def test_enforce_limit_never_drops_pinned():
    h = ClipHistory(max_unpinned=2)
    first = h.add("keep-me")
    h.toggle_pin(first.id)
    for i in range(5):
        h.add(f"item-{i}")
    assert any(e.text == "keep-me" for e in h.all())
    assert len(h.unpinned()) == 2


def test_json_roundtrip():
    h = ClipHistory()
    a = h.add("alpha")
    h.add("beta")
    h.toggle_pin(a.id)
    h.set_label(a.id, "Alpha label")

    data = h.to_json()
    restored = ClipHistory.from_json(data)

    assert len(restored) == 2
    restored_alpha = restored.find(a.id)
    assert restored_alpha is not None
    assert restored_alpha.pinned is True
    assert restored_alpha.label == "Alpha label"


def test_from_json_handles_garbage():
    restored = ClipHistory.from_json("not json at all")
    assert len(restored) == 0

    restored2 = ClipHistory.from_json("{}")
    assert len(restored2) == 0

    restored3 = ClipHistory.from_json('{"entries": [{"bad": "entry"}]}')
    assert len(restored3) == 0


def test_save_and_load_roundtrip(tmp_path: Path):
    h = ClipHistory()
    h.add("one")
    h.add("two")
    path = tmp_path / "history.json"
    h.save(path)

    loaded = ClipHistory.load(path)
    assert len(loaded) == 2
    assert [e.text for e in loaded.all()] == ["two", "one"]


def test_load_missing_file_returns_empty(tmp_path: Path):
    loaded = ClipHistory.load(tmp_path / "does_not_exist.json")
    assert len(loaded) == 0


def test_preview_collapses_whitespace():
    e = new_entry("hello\n\n   world   \t foo")
    assert e.preview() == "hello world foo"


def test_preview_truncates_long_text():
    e = new_entry("x" * 300)
    preview = e.preview(max_len=160)
    assert len(preview) == 160
    assert preview.endswith("\u2026")


def test_line_and_char_count():
    e = new_entry("a\nb\nc")
    assert e.line_count() == 3
    assert e.char_count() == 5
