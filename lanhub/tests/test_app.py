"""Model and page tests (offscreen). The HTTP layer is covered in test_core.py."""
import json
import socket
import urllib.error
import urllib.request

import pytest
from PyQt6.QtCore import Qt

from lanhub.ui import workers
from lanhub.ui.main_window import MainWindow
from lanhub.ui.model import AppModel
from lanhub.ui.settings import Settings


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def model(qtbot, tmp_path):
    settings = Settings("lanhub-test", path=tmp_path / "s.ini")
    settings.set("folder", str(tmp_path / "share"))
    settings.set("port", free_port())
    m = AppModel(settings)
    yield m
    m.shutdown()
    workers.cancel_all()


def http(model, path, data=None, method=None):
    url = f"http://127.0.0.1:{model.config.port}{path}"
    req = urllib.request.Request(url, data=data, method=method or ("POST" if data is not None else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_start_stop_toggle(qtbot, model):
    with qtbot.waitSignal(model.running_changed, timeout=2000):
        model.start()
    assert model.running and model.url.endswith(f":{model.config.port}")
    assert http(model, "/api/state")[0] == 200
    with qtbot.waitSignal(model.running_changed, timeout=2000):
        model.stop()
    assert not model.running


def test_port_in_use_reports_error(qtbot, model):
    busy = socket.socket()
    busy.bind(("0.0.0.0", model.config.port))
    busy.listen()
    try:
        with qtbot.waitSignal(model.message, timeout=2000) as blocker:
            model.start()
        assert "already in use" in blocker.args[0] and blocker.args[1] == "error"
        assert not model.running
    finally:
        busy.close()


def test_change_port_while_running_restarts(qtbot, model):
    model.start()
    new_port = free_port()
    model.set_option("port", new_port)
    assert model.running and model.config.port == new_port
    assert model.settings.get("port", 0, int) == new_port
    assert http(model, "/api/state")[0] == 200


def test_options_persist_and_apply_live(qtbot, model):
    model.start()
    model.set_option("allow_upload", False)
    assert http(model, "/api/upload?name=a.txt", b"x")[0] == 403
    assert model.settings.get("allow_upload", True, bool) is False
    model.set_option("allow_upload", True)
    assert http(model, "/api/upload?name=a.txt", b"x")[0] == 201


def test_upload_refreshes_file_list(qtbot, model):
    model.start()
    with qtbot.waitSignal(model.files_loaded, timeout=3000, check_params_cb=lambda f: len(f) == 1):
        assert http(model, "/api/upload?name=doc.txt", b"hello")[0] == 201
    assert [f.name for f in model.files] == ["doc.txt"]


def test_import_paths_copies_files_and_reports(qtbot, model, tmp_path):
    a = tmp_path / "a.bin"
    a.write_bytes(b"a" * 600_000)
    folder = tmp_path / "dir"
    folder.mkdir()
    with qtbot.waitSignal(model.job_finished, timeout=5000) as blocker:
        model.import_paths([str(a), str(folder)])
    assert blocker.args[0] == "Added 1 file, skipped 1 folder"
    qtbot.waitUntil(lambda: [f.name for f in model.files] == ["a.bin"], timeout=3000)
    qtbot.waitUntil(lambda: not model.busy, timeout=3000)


def test_export_file(qtbot, model, tmp_path):
    model.start()
    http(model, "/api/upload?name=out.bin", b"z" * 1000)
    qtbot.waitUntil(lambda: model.store.list() != [], timeout=3000)
    dest = tmp_path / "saved.bin"
    with qtbot.waitSignal(model.job_finished, timeout=5000):
        model.export_file("out.bin", str(dest))
    assert dest.read_bytes() == b"z" * 1000


def test_delete_files(qtbot, model):
    model.start()
    http(model, "/api/upload?name=gone.txt", b"x")
    qtbot.waitUntil(lambda: model.store.list() != [], timeout=3000)
    with qtbot.waitSignal(model.message, timeout=3000):
        model.delete_files(["gone.txt"])
    assert model.store.list() == []


def test_pin_is_hashed_stored_and_enforced(qtbot, model):
    model.start()
    with qtbot.waitSignal(model.message, timeout=5000):
        model.set_pin("2468")
    stored = model.settings.get("pin_hash", "", str)
    assert stored.startswith("scrypt$") and "2468" not in stored
    assert http(model, "/api/files")[0] == 401
    with qtbot.waitSignal(model.message, timeout=5000):
        model.set_pin("")
    assert model.settings.get("pin_hash", "x", str) == ""
    assert http(model, "/api/files")[0] == 200


def test_set_folder_switches_share(qtbot, model, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    (other / "x.txt").write_text("x")
    with qtbot.waitSignal(model.files_loaded, timeout=3000, check_params_cb=lambda f: len(f) == 1):
        model.set_folder(str(other))
    assert model.store.root == other.resolve()


def test_next_address_cycles(model):
    model._ips = ["10.0.0.2", "192.168.1.5"]
    model._ip_index = 0
    model.next_address()
    assert model.url.startswith("http://192.168.1.5:")
    model.next_address()
    assert model.url.startswith("http://10.0.0.2:")


def test_url_for_quotes_names(model):
    assert model.url_for("گزارش a.txt").split("/files/")[1] == "%DA%AF%D8%B2%D8%A7%D8%B1%D8%B4%20a.txt"


# ---------------------------------------------------------------- pages
@pytest.fixture
def window(qtbot, model):
    w = MainWindow(model, model.settings)
    qtbot.addWidget(w)
    w.show()
    return w


def test_window_pages_switch(qtbot, window):
    for key in ("files", "activity", "settings", "hub"):
        window.nav.set_current(key)
        assert window.stack.currentWidget() is window.pages[key]


def test_hub_view_reflects_state(qtbot, window, model):
    hub = window.pages["hub"]
    assert hub.status.text() == "Offline" and not hub.toggle.isChecked()
    qtbot.mouseClick(hub.toggle, Qt.MouseButton.LeftButton)
    assert model.running and hub.status.text() == "Online" and hub.toggle.isChecked()
    assert "No PIN" in hub.guard_text.text()


def test_files_view_filter_and_selection_bar(qtbot, window, model):
    model.start()
    for name in ("alpha.txt", "beta.txt", "gamma.log"):
        http(model, f"/api/upload?name={name}", b"x" * 10)
    view = window.pages["files"]
    qtbot.waitUntil(lambda: view.table.rowCount() == 3, timeout=4000)
    assert not view.bar.isVisible()
    view.search.setText("txt")
    hidden = [view.table.isRowHidden(r) for r in range(3)]
    assert sorted(hidden) == [False, False, True]
    view.search.setText("")
    view.table.selectRow(0)
    assert view.bar.isVisibleTo(view) and "1 selected" in view.sel_text.text()
    view.table.selectAll()
    assert "3 selected" in view.sel_text.text() and not view.b_save.isEnabled()


def test_files_view_empty_state(qtbot, window):
    view = window.pages["files"]
    assert view.stack.currentWidget() is view.empty


def test_activity_view_logs_live_events(qtbot, window, model):
    view = window.pages["activity"]
    model.start()
    http(model, "/api/upload?name=a.txt", b"hello")
    qtbot.waitUntil(lambda: view.table.rowCount() >= 2, timeout=3000)
    kinds = [view.table.item(r, 1).text() for r in range(view.table.rowCount())]
    assert "Received" in kinds and "Server started" in kinds
    view.clear()
    assert view.table.rowCount() == 0 and view.stack.currentWidget() is view.empty


def test_settings_view_round_trip(qtbot, window, model):
    view = window.pages["settings"]
    assert not view.flags["allow_delete"].isChecked()
    qtbot.mouseClick(view.flags["allow_delete"], Qt.MouseButton.LeftButton)
    assert model.config.allow_delete is True
    view.limit.setValue(25)
    view.limit.editingFinished.emit()
    assert model.config.max_upload_mb == 25
    view.pin.setText("12")
    view._set_pin()
    assert model.config.pin_hash == ""          # too short, refused
    view.pin.setText("1234")
    with qtbot.waitSignal(model.message, timeout=5000):
        view._set_pin()
    assert model.config.pin_hash and view.pin_state.text() == "Active" and view.pin.text() == ""


def test_close_stops_server(qtbot, window, model):
    model.start()
    window.close()
    assert not model.running
