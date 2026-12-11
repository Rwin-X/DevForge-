"""UI tests. Run offscreen: QT_QPA_PLATFORM=offscreen python -m pytest"""

import time

import pytest

from sysinfo_tool.core.live import Sample
from sysinfo_tool.core.report import Section
from sysinfo_tool.ui.main_window import MainWindow
from sysinfo_tool.ui.models import RAW_ROLE
from sysinfo_tool.ui.views import SectionView, process_view
from sysinfo_tool.ui.workers import shutdown


def make_sample(**kw):
    base = dict(timestamp=0.0, cpu_percent=12.5, cpu_per_core=[10.0, 15.0], cpu_freq_mhz=2400.0, mem_percent=40.0,
                mem_used=4 << 30, mem_total=8 << 30, swap_percent=0.0, disk_read_bps=1024.0, disk_write_bps=2048.0,
                net_down_bps=4096.0, net_up_bps=512.0, battery_percent=None, battery_plugged=None, temperature_c=None)
    base.update(kw)
    return Sample(**base)


def wait_for(qtbot, predicate, timeout=15000):
    qtbot.waitUntil(predicate, timeout=timeout)


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    win = MainWindow()
    qtbot.addWidget(win)
    win.show()
    yield win
    win._timer.stop()
    shutdown()


def test_all_sections_load(qtbot, window):
    wait_for(qtbot, lambda: len(window._sections) == 8 and window._pending == 0)
    assert all(s.error is None for s in window._sections.values())
    assert window.refresh_button.isEnabled()
    cpu = window._views["cpu"]
    assert cpu.section() is not None and cpu.section().groups


def test_overview_tiles_update(qtbot, window):
    window.overview.update_sample(make_sample(battery_percent=55.0, battery_plugged=True, temperature_c=47.5))
    assert window.overview.tiles["cpu"]._value.text() == "12.5 %"
    assert window.overview.tiles["battery"]._value.text() == "55.0 %"
    assert window.overview.tiles["temp"]._value.text() == "47.5 \u00b0C"
    window.overview.update_sample(make_sample())
    assert window.overview.tiles["battery"]._value.text() == "No battery"
    assert window.overview.tiles["net_d"]._value.text() == "4.00 KiB/s"


def test_section_view_renders_groups_and_notes(qtbot):
    view = SectionView("x", "Example")
    qtbot.addWidget(view)
    sec = Section("x", "Example", notes=["a note"])
    sec.group("Group A").add("Label", "Value")
    sec.group("Group B").add("Other", "Thing")
    view.set_section(sec)
    texts = [w.text() for w in view.findChildren(__import__("PyQt6.QtWidgets", fromlist=["QLabel"]).QLabel)]
    assert "Group A" in texts and "Value" in texts and "a note" in texts


def test_failed_section_shows_error(qtbot):
    view = SectionView("x", "Example")
    qtbot.addWidget(view)
    sec = Section("x", "Example", error="OSError: boom")
    view.set_section(sec)
    labels = [w.text() for w in view.findChildren(__import__("PyQt6.QtWidgets", fromlist=["QLabel"]).QLabel)]
    assert any("boom" in t for t in labels)


def test_table_keeps_selection_across_refresh(qtbot):
    view = process_view()
    qtbot.addWidget(view)
    view.show()
    rows = [{"pid": i, "name": f"p{i}", "user": "u", "cpu": 0.0, "rss": 1, "mem_percent": 0.0, "threads": 1,
             "status": "r", "started": "", "exe": ""} for i in range(1, 50)]
    view.set_rows(rows)
    view.view.selectRow(4)
    selected = view.view.selectionModel().selectedRows()[0]
    assert view.proxy.data(selected, RAW_ROLE) == 5
    view.set_rows([dict(r, cpu=1.0) for r in rows])
    selected = view.view.selectionModel().selectedRows()
    assert len(selected) == 1 and view.proxy.data(selected[0], RAW_ROLE) == 5


def test_table_filter(qtbot):
    view = process_view()
    qtbot.addWidget(view)
    rows = [{"pid": 1, "name": "alpha", "user": "u"}, {"pid": 2, "name": "beta", "user": "u"}]
    view.set_rows(rows)
    view.search.setText("alp")
    assert view.proxy.rowCount() == 1


def test_export_formats(qtbot, window, tmp_path, monkeypatch):
    wait_for(qtbot, lambda: window._report() is not None)
    from PyQt6.QtWidgets import QFileDialog

    for suffix, needle in ((".json", '"sections"'), (".txt", "System Information report"), (".md", "## CPU")):
        target = tmp_path / f"report{suffix}"
        monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, t=target, **k: (str(t), "")))
        window.export_report()
        assert needle in target.read_text(encoding="utf-8")


def test_export_before_ready_does_not_write(qtbot, window, tmp_path, monkeypatch):
    window._sections.clear()
    from PyQt6.QtWidgets import QFileDialog

    called = []
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: called.append(1) or ("", "")))
    window.export_report()
    assert not called


def test_live_tick_and_processes_page(qtbot, window):
    wait_for(qtbot, lambda: window.overview.tiles["mem"]._value.text() != "-")
    window.nav.set_current("processes")
    wait_for(qtbot, lambda: window.processes.model.rowCount() > 0)
    window.nav.set_current("connections")
    wait_for(qtbot, lambda: "connections" not in window._busy)


def test_screenshot_captures_full_page_and_saves(qtbot, window, tmp_path, monkeypatch):
    wait_for(qtbot, lambda: len(window._sections) == 8 and window._pending == 0)
    window.nav.set_current("cpu")
    qtbot.wait(300)
    view = window._views["cpu"]
    pixmap = window.capture_current_page()
    assert not pixmap.isNull()
    viewport_height = view._scroll.viewport().height()
    assert pixmap.height() / pixmap.devicePixelRatio() > view.height() - 1 or pixmap.height() > viewport_height

    from PyQt6.QtWidgets import QFileDialog

    target = tmp_path / "shot.png"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(target), "")))
    window.save_screenshot()
    data = target.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 5000


def test_screenshot_of_table_page(qtbot, window):
    window.nav.set_current("processes")
    wait_for(qtbot, lambda: window.processes.model.rowCount() > 0)
    assert not window.capture_current_page().isNull()


def test_screenshot_cancelled_writes_nothing(qtbot, window, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QFileDialog

    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: ("", "")))
    window.save_screenshot()
    assert not list(tmp_path.glob("*.png"))
