import os

from filesentry.core import fim


def test_detects_changes(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_text("one")
    b.write_text("two")
    base, errors = fim.scan([str(tmp_path)])
    assert not fim.compare(base, base, errors)
    a.write_text("changed")
    b.unlink()
    (tmp_path / "c").write_text("new")
    kinds = {os.path.basename(c.path): c.kind for c in fim.compare(base, *fim.scan([str(tmp_path)]))}
    assert kinds == {"a": "modified", "b": "removed", "c": "added"}


def test_unreadable_is_not_removed():
    entry = fim.Entry("x", 1, 0o100644, 0, 0)
    changes = fim.compare({"/d/f": entry}, {}, {"/d": "Permission denied"})
    assert {c.kind for c in changes} == {"unreadable"}


def test_baseline_roundtrip(tmp_path):
    entries = {"/f": fim.Entry("x", 1, 0o100644, 0, 0)}
    fim.save_baseline(tmp_path / "base.json", ["/f"], entries)
    assert fim.load_baseline(tmp_path / "base.json") == (["/f"], entries)
