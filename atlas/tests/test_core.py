import pytest

from atlas import core


def test_links_rename_and_search(tmp_path):
    vault = core.Vault(tmp_path)
    vault.write("A", "see [[b|bee]] #idea")
    vault.write("B", "body")
    assert vault.backlinks("B") == ["A"]
    assert vault.graph()[1] == [(0, 1)]
    assert vault.search("#idea") == ["A"]
    vault.rename("B", "C")
    assert vault.read("A") == "see [[C|bee]] #idea"


def test_unsafe_names_and_clash(tmp_path):
    vault = core.Vault(tmp_path)
    for bad in ("../x", "a/b", "CON", ""):
        with pytest.raises(ValueError):
            vault.write(bad, "")
    vault.create("one")
    vault.create("two")
    with pytest.raises(ValueError):
        vault.rename("one", "TWO")


def test_layout_in_unit_square():
    assert all(0 <= v <= 1 for point in core.layout(5, [(0, 1)]) for v in point)
