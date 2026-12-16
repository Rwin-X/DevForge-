import json

import pytest

from sealcheck.core.engine import Cancelled, IntegrityError, create_baseline, scan, verify


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "data"
    (root / "sub").mkdir(parents=True)
    (root / "a.txt").write_text("1")
    (root / "sub" / "b.txt").write_text("2")
    return root, str(tmp_path / "m.json")


def test_detects_modified_added_removed(tree):
    root, m = tree
    assert create_baseline(str(root), m) == 2
    assert verify(str(root), m).clean
    (root / "a.txt").write_text("changed")
    (root / "sub" / "b.txt").unlink()
    (root / "c.txt").write_text("new")
    report = verify(str(root), m)
    assert report.modified == ["a.txt"]
    assert report.removed == ["sub/b.txt"]
    assert report.added == ["c.txt"]


def test_baseline_inside_root_is_not_reported(tree):
    root, _ = tree
    inside = str(root / "baseline.json")
    create_baseline(str(root), inside)
    assert verify(str(root), inside).clean


def test_protected_baseline_roundtrip_and_failures(tree):
    root, m = tree
    create_baseline(str(root), m, "secret")
    assert verify(str(root), m, "secret").clean
    with pytest.raises(IntegrityError):
        verify(str(root), m, "wrong")
    with pytest.raises(IntegrityError):
        verify(str(root), m)  # protected but no passphrase


def test_tampered_baseline_is_rejected(tree):
    root, m = tree
    create_baseline(str(root), m, "secret")
    data = json.load(open(m))
    data["body"]["files"]["a.txt"]["sha256"] = "0" * 64
    json.dump(data, open(m, "w"))
    with pytest.raises(IntegrityError):
        verify(str(root), m, "secret")


def test_auth_stripping_is_rejected(tree):
    root, m = tree
    create_baseline(str(root), m, "secret")
    data = json.load(open(m))
    data["auth"] = None
    json.dump(data, open(m, "w"))
    with pytest.raises(IntegrityError):
        verify(str(root), m, "secret")


def test_garbage_and_cancel(tree, tmp_path):
    root, _ = tree
    bad = tmp_path / "bad.json"
    bad.write_text("not json")
    with pytest.raises(IntegrityError):
        verify(str(root), str(bad))
    with pytest.raises(Cancelled):
        scan(str(root), cancel=lambda: True)
