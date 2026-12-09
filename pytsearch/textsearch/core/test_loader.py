from pathlib import Path

from textsearch.core.loader import LoadError, load_text_file


def test_load_utf8(tmp_path: Path):
    f = tmp_path / "sample.txt"
    f.write_text("hello world\nsecond line", encoding="utf-8")
    assert load_text_file(f) == "hello world\nsecond line"


def test_load_latin1(tmp_path: Path):
    f = tmp_path / "sample.txt"
    f.write_bytes("café".encode("latin-1"))
    assert load_text_file(f) == "café"


def test_load_persian_utf8(tmp_path: Path):
    f = tmp_path / "sample.txt"
    text = "این یک متن آزمایشی است"
    f.write_text(text, encoding="utf-8")
    assert load_text_file(f) == text
