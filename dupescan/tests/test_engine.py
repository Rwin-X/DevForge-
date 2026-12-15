import pytest

from dupescan.core.engine import Cancelled, delete_files, find_duplicates, human_size


@pytest.fixture
def tree(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "a.txt").write_bytes(b"hello world" * 100)
    (tmp_path / "sub" / "b.txt").write_bytes(b"hello world" * 100)
    (tmp_path / "sub" / "c.txt").write_bytes(b"hello world" * 100)
    (tmp_path / "same_size.txt").write_bytes(b"HELLO WORLD" * 100)  # same size, different content
    (tmp_path / "unique.txt").write_bytes(b"x")
    return tmp_path


def test_finds_only_true_duplicates(tree):
    groups = find_duplicates(str(tree))
    assert len(groups) == 1
    assert len(groups[0].paths) == 3
    assert groups[0].wasted == 2 * 1100


def test_difference_after_head_is_detected(tmp_path):
    head = b"A" * (64 * 1024)
    (tmp_path / "x").write_bytes(head + b"1")
    (tmp_path / "y").write_bytes(head + b"2")
    assert find_duplicates(str(tmp_path)) == []


def test_cancel(tree):
    with pytest.raises(Cancelled):
        find_duplicates(str(tree), cancel=lambda: True)


def test_bad_root(tmp_path):
    with pytest.raises(NotADirectoryError):
        find_duplicates(str(tmp_path / "missing"))


def test_delete_files(tree):
    deleted, errors = delete_files([str(tree / "a.txt"), str(tree / "nope.txt")])
    assert len(deleted) == 1 and len(errors) == 1
    assert not (tree / "a.txt").exists()


def test_human_size():
    assert human_size(512) == "512 B"
    assert human_size(2048) == "2.0 KB"
