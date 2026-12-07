from pathlib import Path

import pytest

from minimal_player.core.library import is_audio, natural_key, scan
from minimal_player.core.queue import PlayQueue
from minimal_player.core.timefmt import format_ms


def test_format_ms():
    assert format_ms(0) == "0:00"
    assert format_ms(72_000) == "1:12"
    assert format_ms(3_725_000) == "1:02:05"
    assert format_ms(-5) == "0:00"


def test_is_audio():
    assert is_audio("a.MP3")
    assert is_audio(Path("x/y.flac"))
    assert not is_audio("cover.jpg")
    assert not is_audio("noext")


def test_natural_order():
    names = [Path("10.mp3"), Path("2.mp3"), Path("1.mp3")]
    assert [p.name for p in sorted(names, key=natural_key)] == ["1.mp3", "2.mp3", "10.mp3"]


def test_scan_folder_and_files(tmp_path):
    (tmp_path / "b").mkdir()
    (tmp_path / ".hidden").mkdir()
    (tmp_path / "10.mp3").write_bytes(b"")
    (tmp_path / "2.mp3").write_bytes(b"")
    (tmp_path / "cover.jpg").write_bytes(b"")
    (tmp_path / "b" / "x.ogg").write_bytes(b"")
    (tmp_path / ".hidden" / "no.mp3").write_bytes(b"")
    found = scan([tmp_path])
    assert [p.name for p in found] == ["2.mp3", "10.mp3", "x.ogg"]
    # duplicates collapse; a direct file path works; non-audio is ignored
    again = scan([tmp_path / "2.mp3", tmp_path / "2.mp3", tmp_path / "cover.jpg"])
    assert [p.name for p in again] == ["2.mp3"]


def test_scan_cancel(tmp_path):
    (tmp_path / "a.mp3").write_bytes(b"")

    def boom():
        raise RuntimeError("cancelled")

    with pytest.raises(RuntimeError):
        scan([tmp_path], check=boom)


def test_queue_navigation():
    tracks = [Path("a.mp3"), Path("b.mp3"), Path("c.mp3")]
    q = PlayQueue()
    assert q.current is None and q.next() is None and q.previous() is None
    q.set_tracks(tracks)
    assert q.current == tracks[0]
    assert q.next() == tracks[1]
    assert q.next() == tracks[2]
    assert q.next() is None and q.index == 2
    assert q.previous() == tracks[1]
    assert q.select(0) == tracks[0]
    assert q.select(9) is None and q.index == 0
