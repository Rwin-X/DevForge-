import json

import pytest

from snipvault.core.store import Store, normalize_tags


@pytest.fixture(params=[True, False], ids=["fts5", "like-fallback"])
def store(request):
    s = Store(fts=request.param)
    s.add("Git undo last commit", "git, bash", "git reset --soft HEAD~1")
    s.add("Python venv", "python", "python -m venv .venv")
    s.add("Docker prune", "docker", "docker system prune -af")
    return s


def test_prefix_tag_and_multiword_search(store):
    assert [s.title for s in store.search("pyth")] == ["Python venv"]
    assert [s.title for s in store.search("bash")] == ["Git undo last commit"]
    assert [s.title for s in store.search("prune docker")] == ["Docker prune"]
    assert store.search("nothing_here") == []


def test_hostile_query_does_not_raise(store):
    store.search('c++ ("test" OR * NEAR')


def test_update_and_delete_keep_index_consistent(store):
    snip = store.search("pyth")[0]
    store.update(snip.id, "Renamed", "x", "body")
    assert store.search("pyth") == []
    assert store.search("renamed")[0].id == snip.id
    store.delete(snip.id)
    assert store.search("renamed") == []
    assert len(store.search()) == 2


def test_empty_query_lists_newest_first(store):
    assert [s.title for s in store.search()][0] == "Docker prune"


def test_json_roundtrip_skips_duplicates(store, tmp_path):
    path = str(tmp_path / "s.json")
    assert store.export_json(path) == 3
    other = Store()
    assert other.import_json(path) == 3
    assert other.import_json(path) == 0


def test_import_rejects_wrong_shape(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"title": "x"}))
    with pytest.raises(ValueError):
        Store().import_json(str(bad))


def test_normalize_tags():
    assert normalize_tags(" Git,  bash git ") == "git, bash"
