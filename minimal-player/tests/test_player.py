import math
import struct
import wave
from pathlib import Path

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtMultimedia import QMediaPlayer
from PyQt6.QtTest import QTest

from minimal_player.ui.line_slider import LineSlider
from minimal_player.ui.main_window import MainWindow
from minimal_player.ui.settings import Settings
from minimal_player.ui import theme, workers


def make_wav(path: Path, seconds: float, freq: float) -> None:
    rate = 22050
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = (int(8000 * math.sin(2 * math.pi * freq * i / rate)) for i in range(int(rate * seconds)))
        w.writeframes(b"".join(struct.pack("<h", f) for f in frames))


@pytest.fixture
def music(tmp_path):
    folder = tmp_path / "Album"
    folder.mkdir()
    for i, name in enumerate(["01 a", "02 b", "10 c"]):
        make_wav(folder / f"{name}.wav", 1.0, 220 + 50 * i)
    (folder / "cover.jpg").write_bytes(b"")
    return folder


@pytest.fixture
def window(qtbot, tmp_path):
    win = MainWindow(Settings("minimal_player_test", path=str(tmp_path / "s.ini")))
    qtbot.addWidget(win)
    win.show()
    yield win
    win._player.stop()
    workers.cancel_all()
    theme.set_theme("mint")  # palette constants are module globals: do not leak between tests


def test_starts_on_empty_state(window):
    assert window._stack.currentWidget() is window._empty
    assert not window._btn_play.isEnabled()
    window.toggle_play()  # must not crash with no track
    window.next_track()
    window.previous_track()


def test_load_folder_fills_list_in_natural_order(window, music, qtbot):
    window.load_paths([str(music)])
    qtbot.waitUntil(lambda: window._list.count() == 3, timeout=5000)
    assert [window._list.item(i).text() for i in range(3)] == ["01 a", "02 b", "10 c"]
    assert window._stack.currentWidget() is window._player_page
    assert window._queue.current.name == "01 a.wav"
    assert window._list.currentRow() == 0
    assert window._btn_play.isEnabled()


def test_folder_without_audio_keeps_empty_state(window, tmp_path, qtbot):
    empty = tmp_path / "none"
    empty.mkdir()
    window.load_paths([str(empty)])
    qtbot.wait(300)
    assert window._stack.currentWidget() is window._empty


def test_next_previous_and_double_click(window, music):
    from minimal_player.core.library import scan

    window.set_queue(scan([music]), autoplay=False)
    window.next_track()
    assert window._queue.current.name == "02 b.wav"
    assert window._list.currentRow() == 1
    window.next_track()
    window.next_track()  # at the end: stays on the last track
    assert window._queue.current.name == "10 c.wav"
    window.previous_track()
    assert window._queue.current.name == "02 b.wav"
    window._on_item_activated(window._list.item(0))
    assert window._queue.current.name == "01 a.wav"


def test_volume_keys_clamp_and_sync_slider(window):
    window._set_volume(0.98)
    window._volume_up()
    assert window._audio.volume() == pytest.approx(1.0)
    assert window._volume.value() == pytest.approx(1.0)
    window._set_volume(0.02)
    window._volume_down()
    assert window._audio.volume() == pytest.approx(0.0)


def test_volume_saved_on_close(qtbot, tmp_path):
    ini = tmp_path / "s.ini"
    win = MainWindow(Settings("minimal_player_test", path=str(ini)))
    qtbot.addWidget(win)
    win._set_volume(0.3)
    win.close()
    again = Settings("minimal_player_test", path=str(ini))
    assert again.get("volume", 0.7, float) == pytest.approx(0.3, abs=0.01)


def test_line_slider_mouse(qtbot):
    slider = LineSlider()
    qtbot.addWidget(slider)
    slider.resize(101, 20)
    slider.show()
    got = []
    slider.moved.connect(got.append)
    QTest.mouseClick(slider, Qt.MouseButton.LeftButton, pos=slider.rect().center())
    assert got and got[-1] == pytest.approx(0.5, abs=0.02)
    slider.set_value(0.9)  # programmatic changes never emit moved
    assert len(got) == 1


def test_playback_reaches_a_playing_state(window, music, qtbot):
    from minimal_player.core.library import scan

    window.set_queue(scan([music]), autoplay=True)
    try:
        qtbot.waitUntil(
            lambda: window._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState,
            timeout=5000,
        )
    except Exception:
        pytest.skip("no audio backend in this environment")
    assert window._btn_play.toolTip().startswith("Play")


def test_auto_advance_at_end_of_track(window, tmp_path, qtbot):
    folder = tmp_path / "short"
    folder.mkdir()
    make_wav(folder / "1.wav", 0.3, 300)
    make_wav(folder / "2.wav", 0.3, 400)
    window.load_paths([str(folder)])
    qtbot.waitUntil(lambda: window._list.count() == 2, timeout=5000)
    try:
        qtbot.waitUntil(lambda: window._queue.index == 1, timeout=6000)
    except Exception:
        pytest.skip("no audio backend in this environment")
    assert window._list.currentRow() == 1
    assert window._title.text().startswith("2")


def test_all_palettes_are_complete():
    import re

    keys = {"BG_BASE", "BG_ELEVATED", "BG_HOVER", "BG_SUNKEN", "BORDER",
            "TEXT_PRIMARY", "TEXT_SECONDARY", "TEXT_TERTIARY", "ACCENT", "DANGER"}
    for name, palette in theme.THEMES.items():
        assert keys <= palette.keys(), name
        for key in keys:
            assert re.fullmatch(r"#[0-9a-f]{6}", palette[key]), (name, key)


def test_theme_cycles_persists_and_restyles(window, tmp_path, qtbot):
    names = theme.theme_names()
    assert theme.current_theme() == "mint"
    window.next_theme()
    assert theme.current_theme() == names[1]
    assert theme.ACCENT == theme.THEMES[names[1]]["ACCENT"]
    from PyQt6.QtWidgets import QApplication

    assert theme.ACCENT in QApplication.instance().styleSheet()
    window.previous_theme()
    window.previous_theme()  # wraps backwards to the last palette
    assert theme.current_theme() == names[-1]
    for _ in names:
        window.next_theme()
    assert theme.current_theme() == names[-1]
    assert window._settings.get("theme", "", str) == names[-1]


def test_theme_survives_empty_state_rebuild(window):
    before = window._empty
    window.set_theme("ember")
    assert window._empty is not before
    assert window._stack.currentWidget() is window._empty


def test_stored_theme_is_used_at_startup(qtbot, tmp_path):
    ini = str(tmp_path / "t.ini")
    first = MainWindow(Settings("minimal_player_test", path=ini))
    qtbot.addWidget(first)
    first.set_theme("grid", announce=False)
    first.close()
    theme.set_theme("mint")
    second = MainWindow(Settings("minimal_player_test", path=ini))
    qtbot.addWidget(second)
    try:
        assert theme.current_theme() == "grid"
    finally:
        theme.set_theme("mint")


def test_unknown_theme_is_ignored(window):
    window.set_theme("does-not-exist")
    assert theme.current_theme() == "mint"
    with pytest.raises(KeyError):
        theme.set_theme("does-not-exist")
