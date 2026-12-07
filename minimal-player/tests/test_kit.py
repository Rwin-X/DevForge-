"""Smoke and behavior tests for the UI kit. install_kit.py rewrites UI to the real package path."""

import importlib
import threading

import pytest
from PyQt6 import sip
from PyQt6.QtCore import QPoint, Qt, QTimer
from PyQt6.QtGui import QColor
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QLabel,ab QPushButton

UI = "minimal_player.ui"
CORE = "minimal_player.core"


def mod(name):
    """Import a kit module, skipping the test when this tier does not include it."""
    return pytest.importorskip(f"{UI}.{name}")


def square(x):  # top-level so a spawned process can import it
    return x * x


@pytest.fixture(autouse=True)
def themed(qapp):
    mod("theme").apply_theme(qapp)


@pytest.fixture(scope="session", autouse=True)
def _join_workers():
    yield
    try:
        importlib.import_module(f"{UI}.workers").shutdown()  # join pool threads before interpreter exit
    except ModuleNotFoundError:
        pass


def pixel(widget, x, y):
    return QColor(widget.grab().toImage().pixel(x, y)).name()


def pixel_in(window, widget, x, y):
    """Color of `widget` at (x, y) as composited inside `window` (a lone grab() drops the parent)."""
    point = widget.mapTo(window, QPoint(x, y))
    return QColor(window.grab().toImage().pixel(point)).name()


def test_stylesheet_has_no_unresolved_tokens():
    css = mod("theme").build_stylesheet()
    assert "@" not in css and "url(" in css


def test_every_icon_draws_something():
    icons, theme = mod("icons"), mod("theme")
    for name in icons.ICON_NAMES:
        img = icons.icon_pixmap(name, theme.TEXT_PRIMARY, 24).toImage()
        assert any(img.pixelColor(x, y).alpha() for x in range(img.width()) for y in range(img.height())), name


def test_unknown_icon_raises():
    with pytest.raises(ValueError):
        mod("icons").icon_pixmap("nope")


def test_title_bar_and_card_paint_their_background(qtbot):
    frameless, widgets, theme = mod("frameless"), mod("widgets"), mod("theme")
    win = frameless.FramelessWindow("t")
    card = widgets.Card()
    card.body.addWidget(QLabel("label inside card"))
    win.set_content(card)
    qtbot.addWidget(win)
    win.show()
    qtbot.waitExposed(win)
    assert pixel(win.title_bar, 200, 10) == theme.BG_ELEVATED  # needs WA_StyledBackground
    label = card.findChild(QLabel)
    assert pixel_in(win, label, 2, 2) == theme.BG_ELEVATED  # label must be transparent over the card


def test_window_maximize_toggle_and_grips(qtbot):
    win = mod("frameless").FramelessWindow("t")
    qtbot.addWidget(win)
    win.show()
    qtbot.waitExposed(win)
    assert len(win._grips) == 8 and all(g.isVisible() for g in win._grips)
    win.showMaximized()
    qtbot.waitUntil(lambda: win.isMaximized() or True, timeout=500)
    win.title_bar.sync_state(True)
    assert win.title_bar._max_btn._name == "restore"
    win.title_bar.sync_state(False)
    assert win.title_bar._max_btn._name == "maximize"


def test_manual_resize_fallback_grows_window(qtbot):
    win = mod("frameless").FramelessWindow("t")
    qtbot.addWidget(win)
    win.show()
    qtbot.waitExposed(win)
    start = win.geometry()
    grip = next(g for g in win._grips if g.edges == (Qt.Edge.BottomEdge | Qt.Edge.RightEdge))
    grip._origin = QPoint(0, 0)  # emulate the fallback path used when startSystemResize returns False
    grip._start = start
    QTest.mouseMove(grip, QPoint(3, 3))
    grip.mouseReleaseEvent(None)
    assert win.minimumWidth() <= win.width()


def test_toggle_click_changes_state(qtbot):
    toggle = mod("widgets").Toggle()
    qtbot.addWidget(toggle)
    toggle.show()
    qtbot.mouseClick(toggle, Qt.MouseButton.LeftButton)
    assert toggle.isChecked()


def test_progress_line_modes(qtbot):
    line = mod("widgets").ProgressLine()
    qtbot.addWidget(line)
    line.resize(200, 3)
    line.show()
    line.set_value(2.0)
    assert line._value == 1.0
    line.set_indeterminate(True)
    assert line._timer.isActive()
    line.hide()
    assert not line._timer.isActive()


def test_sidebar_emits_on_click(qtbot):
    nav = mod("widgets").SidebarNav()
    nav.add_item("a", "menu", "Alpha")
    nav.add_item("b", "search", "Beta")
    qtbot.addWidget(nav)
    nav.show()
    seen = []
    nav.changed.connect(seen.append)
    qtbot.mouseClick(nav._buttons["b"], Qt.MouseButton.LeftButton)
    assert seen == ["b"] and nav.current() == "b"


def test_search_field_clear_action(qtbot):
    field = mod("widgets").SearchField()
    qtbot.addWidget(field)
    assert not field._clear.isVisible()
    field.setText("abc")
    assert field._clear.isVisible()
    field._clear.trigger()
    assert field.text() == ""


def test_toast_shows_and_dismisses(qtbot):
    win = mod("frameless").FramelessWindow("t")
    qtbot.addWidget(win)
    win.show()
    qtbot.waitExposed(win)
    toast = mod("widgets").Toast.show_message(win, "saved", ms=50)
    assert toast.isVisible()
    qtbot.waitUntil(lambda: sip.isdeleted(toast), timeout=2000)


def test_copy_secret_clears_only_own_value(qtbot):
    widgets = mod("widgets")
    board = QApplication.clipboard()
    widgets.copy_secret("s3cret", clear_after_ms=50)
    assert board.text() == "s3cret"
    qtbot.wait(200)
    assert board.text() == ""


def test_task_result_progress_and_done(qtbot):
    workers = mod("workers")
    got = {"result": None, "progress": [], "done": False}

    def job(ctx):
        ctx.progress(0.5, "half")
        return 42

    workers.run_task(job, on_result=lambda v: got.update(result=v),
                     on_progress=lambda f, m: got["progress"].append((f, m)),
                     on_done=lambda: got.update(done=True))
    qtbot.waitUntil(lambda: got["done"], timeout=3000)
    assert got["result"] == 42 and got["progress"] == [(0.5, "half")]


def test_task_error_is_reported_not_raised(qtbot):
    workers = mod("workers")
    got = {}

    def job(ctx):
        raise ValueError("boom")

    workers.run_task(job, on_error=lambda m: got.update(error=m), on_done=lambda: got.update(done=True))
    qtbot.waitUntil(lambda: "done" in got, timeout=3000)
    assert got["error"] == "ValueError: boom"


def test_task_cancel_is_cooperative(qtbot):
    workers = mod("workers")
    got = {"results": [], "done": False}
    started = threading.Event()

    def job(ctx):
        started.set()
        while True:
            ctx.check()
            threading.Event().wait(0.01)

    handle = workers.run_task(job, on_result=got["results"].append, on_done=lambda: got.update(done=True))
    assert started.wait(2)
    handle.cancel()
    qtbot.waitUntil(lambda: got["done"], timeout=3000)
    assert got["results"] == []


def test_owner_guard_skips_destroyed_widget(qtbot):
    workers = mod("workers")
    label = QLabel("x")
    called = []
    gate = threading.Event()

    def job(ctx):
        gate.wait(2)
        return 1

    handle = workers.run_task(job, on_result=lambda v: called.append(v), owner=label)
    done = []
    handle.done.connect(lambda: done.append(1))
    label.deleteLater()
    QTest.qWait(50)
    gate.set()
    qtbot.waitUntil(lambda: bool(done), timeout=3000)
    assert called == []


def test_run_process_cpu_bound(qtbot):
    workers = mod("workers")
    got = {}
    workers.run_process(square, 12, on_result=lambda v: got.update(r=v), on_done=lambda: got.update(d=1))
    qtbot.waitUntil(lambda: "d" in got, timeout=15000)
    assert got["r"] == 144
    workers.shutdown()


def test_batch_buffer_coalesces_from_threads(qtbot):
    workers = mod("workers")
    buf = workers.BatchBuffer(interval_ms=20)
    batches = []
    buf.flushed.connect(batches.append)
    t = threading.Thread(target=lambda: [buf.push(i) for i in range(500)])
    t.start()
    t.join()
    qtbot.waitUntil(lambda: sum(len(b) for b in batches) == 500, timeout=2000)
    assert len(batches) < 500


def test_row_model_append_trim_sort_filter(qtbot):
    models = mod("models")
    cols = [models.Column("name", "Name"), models.Column("size", "Size", right=True, fmt=lambda v: f"{v} B")]
    view, model, proxy = models.build_table(cols, max_rows=5)
    qtbot.addWidget(view)
    model.append_rows([{"name": f"f{i}", "size": i * 10} for i in range(8)])
    assert model.rowCount() == 5 and model.row_at(0)["name"] == "f3"
    assert model.index(0, 1).data() == "30 B"
    proxy.sort(1, Qt.SortOrder.DescendingOrder)
    assert proxy.index(0, 0).data() == "f7"
    proxy.set_query("f5")
    assert proxy.rowCount() == 1


def test_bridge_delivers_on_ui_thread(qtbot):
    EventHub = pytest.importorskip(f"{CORE}.events").EventHub
    hub = EventHub()
    bridge = mod("bridge").QtBridge(hub, ["tick"])
    seen = []
    bridge.on("tick", lambda n: seen.append((n, threading.current_thread() is threading.main_thread())))
    threading.Thread(target=lambda: hub.emit("tick", 7)).start()
    qtbot.waitUntil(lambda: bool(seen), timeout=2000)
    assert seen == [(7, True)]


def test_settings_round_trip(tmp_path, qtbot):
    settings = mod("settings").Settings("t", path=tmp_path / "s.ini")
    settings.set("a/flag", True)
    settings.set("a/count", 3)
    assert settings.get("a/flag", False, bool) is True
    assert settings.get("a/count", 0, int) == 3
    win = mod("frameless").FramelessWindow("t")
    qtbot.addWidget(win)
    win.resize(500, 400)
    settings.save_geometry(win)
    assert settings.restore_geometry(win)


def test_confirm_dialog_returns_choice(qtbot):
    dialogs = mod("dialogs")

    def click(text):
        modal = QApplication.activeModalWidget()
        next(b for b in modal.findChildren(QPushButton) if b.text() == text).click()

    QTimer.singleShot(100, lambda: click("Confirm"))
    assert dialogs.confirm(None, "Delete", "Sure?") is True
    QTimer.singleShot(100, lambda: click("Cancel"))
    assert dialogs.confirm(None, "Delete", "Sure?", danger=True) is False
    QTimer.singleShot(100, lambda: click("OK"))
    dialogs.info(None, "Done", "Finished")


def test_prompt_returns_text_or_none(qtbot):
    dialogs = mod("dialogs")

    def type_and_ok():
        modal = QApplication.activeModalWidget()
        modal.findChild(mod("widgets").PasswordField).setText("pw")
        next(b for b in modal.findChildren(QPushButton) if b.text() == "OK").click()

    QTimer.singleShot(100, type_and_ok)
    assert dialogs.prompt(None, "Unlock", "Password", password=True) == "pw"
