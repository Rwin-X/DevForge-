"""Behavior tests for the CipherBox window. They run the real worker pipeline offscreen."""

import os
import shutil
from pathlib import Path

import pytest
from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QDialog

from cipherbox.core import crypto, strength
from cipherbox.core.crypto import KdfParams, encrypt_path, is_cipherbox_file
from cipherbox.core.generate import generate_passphrase
from cipherbox.ui import pages, settings_page, text_page, workers
from cipherbox.ui.autolock import AutoLock
from cipherbox.ui.main_window import MainWindow
from cipherbox.ui.passphrase_dialog import PassphraseDialog
from cipherbox.ui.strength_meter import StrengthMeter
from cipherbox.ui.theme import apply_theme

PASSWORD = "correct horse battery"
OTHER_PASSWORD = "purple monkey dishwasher"
FAST = KdfParams(log_n=10, r=8, p=1)


@pytest.fixture
def window(qtbot, qapp, tmp_path, monkeypatch):
    apply_theme(qapp)
    workers.install(qapp)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))  # isolate saved settings
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    win = MainWindow()
    qtbot.addWidget(win)
    win.show()
    yield win
    workers.cancel_all()


def finish(qtbot, page):
    qtbot.waitUntil(lambda: page._job is None, timeout=30000)


def fill(page, password, confirm=None):
    page.password.setText(password)
    if getattr(page, "confirm_field", None) is not None:
        page.confirm_field.setText(password if confirm is None else confirm)


def make_folder(root: Path) -> Path:
    (root / "inner" / "deep").mkdir(parents=True)
    (root / "one.txt").write_bytes(b"first")
    (root / "inner" / "two.bin").write_bytes(os.urandom(4000))
    (root / "inner" / "deep" / "three.txt").write_bytes(b"third")
    (root / "empty").mkdir()
    return root


def tree_of(root: Path) -> dict:
    return {
        p.relative_to(root).as_posix(): (None if p.is_dir() else p.read_bytes())
        for p in sorted(root.rglob("*"))
    }


class FakeEvent:
    """Minimal stand-in for a drag or drop event."""

    def __init__(self, paths):
        self._urls = [QUrl.fromLocalFile(str(p)) for p in paths]
        self.accepted = False

    def mimeData(self):
        return self

    def urls(self):
        return self._urls

    def acceptProposedAction(self):
        self.accepted = True


# ------------------------------------------------------------------ basic behavior


def test_test_password_is_accepted_by_the_strength_rule():
    assert strength.assess(PASSWORD).acceptable and strength.assess(OTHER_PASSWORD).acceptable


def test_encrypt_button_states(window, tmp_path):
    page = window.pages["encrypt"]
    src = tmp_path / "note.txt"
    src.write_bytes(b"hello")
    assert not page.action_btn.isEnabled()  # nothing selected yet

    page.set_source(src)
    assert not page.action_btn.isEnabled()  # no password

    fill(page, "short")
    assert not page.action_btn.isEnabled()
    assert "too weak" in page.hint_label.text()

    fill(page, "password1")  # long enough, but a very common password
    assert not page.action_btn.isEnabled()
    assert "too weak" in page.hint_label.text()

    fill(page, PASSWORD, confirm="different password")
    assert not page.action_btn.isEnabled()
    assert "do not match" in page.hint_label.text()

    fill(page, PASSWORD)
    assert page.action_btn.isEnabled()
    assert page.hint_label.text() == ""


def test_gui_roundtrip(window, qtbot, tmp_path):
    original = os.urandom(300_000)
    src = tmp_path / "data.bin"
    src.write_bytes(original)

    enc_page = window.pages["encrypt"]
    enc_page.set_source(src)
    assert enc_page.output_label.text().endswith("data.bin.cbx")
    fill(enc_page, PASSWORD)
    enc_page.action_btn.click()
    finish(qtbot, enc_page)

    encrypted = tmp_path / "data.bin.cbx"
    assert is_cipherbox_file(encrypted)
    assert enc_page.password.text() == ""  # secrets are cleared after success
    assert enc_page.status_label.text().startswith("Saved")
    assert enc_page.items[0].state == "done"

    src.unlink()  # so the default decrypt output does not trigger the replace prompt
    dec_page = window.pages["decrypt"]
    window.open_path(encrypted)
    assert window.current_page() is dec_page
    fill(dec_page, PASSWORD)
    assert dec_page.action_btn.isEnabled()
    dec_page.action_btn.click()
    finish(qtbot, dec_page)
    assert src.read_bytes() == original


def test_wrong_password_reports_error_and_leaves_no_output(window, qtbot, tmp_path):
    src = tmp_path / "a.txt"
    src.write_bytes(b"secret")
    enc_page = window.pages["encrypt"]
    enc_page.set_source(src)
    fill(enc_page, PASSWORD)
    enc_page.action_btn.click()
    finish(qtbot, enc_page)

    src.unlink()
    dec_page = window.pages["decrypt"]
    dec_page.set_source(tmp_path / "a.txt.cbx")
    fill(dec_page, "not the password")
    dec_page.action_btn.click()
    finish(qtbot, dec_page)

    assert "Wrong password" in dec_page.status_label.text()
    assert dec_page.items[0].state == "failed"
    assert not src.exists()
    assert not list(tmp_path.glob("*.part"))
    assert not dec_page.action_btn.isHidden()  # controls are restored after a failure
    assert dec_page.cancel_btn.isHidden()


def test_decrypt_rejects_plain_file(window, tmp_path):
    plain = tmp_path / "plain.txt"
    plain.write_bytes(b"not encrypted")
    page = window.pages["decrypt"]
    page.set_source(plain)
    fill(page, PASSWORD)
    assert not page.action_btn.isEnabled()
    assert "not a CipherBox file" in page.items[0].note


def test_cancel_during_key_derivation(window, qtbot, tmp_path):
    src = tmp_path / "c.txt"
    src.write_bytes(b"x" * 1000)
    page = window.pages["encrypt"]
    page.set_source(src)
    fill(page, PASSWORD)
    page.action_btn.click()
    assert not page.cancel_btn.isHidden()
    page.cancel_btn.click()
    finish(qtbot, page)
    assert page.status_label.text() == "Cancelled"
    assert page.items[0].state == "ready"
    assert not (tmp_path / "c.txt.cbx").exists()
    assert not list(tmp_path.glob("*.part"))


def test_open_path_routes_by_suffix(window, tmp_path):
    plain = tmp_path / "x.txt"
    plain.write_bytes(b"1")
    window.open_path(plain)
    assert window.current_page() is window.pages["encrypt"]
    cbx = tmp_path / "y.cbx"
    cbx.write_bytes(b"CBX1" + b"0" * 40)
    window.open_path(cbx)
    assert window.current_page() is window.pages["decrypt"]


def test_open_paths_mixed_and_missing(window, tmp_path):
    a, b = tmp_path / "a.txt", tmp_path / "b.cbx"
    a.write_bytes(b"1")
    b.write_bytes(b"CBX1" + b"0" * 40)
    window.open_paths([a, b])  # a mix goes to Encrypt
    assert window.current_page() is window.pages["encrypt"]
    assert len(window.pages["encrypt"].items) == 2
    window.open_paths([tmp_path / "missing.txt"])  # nothing to open: no change
    assert len(window.pages["encrypt"].items) == 2


def test_nav_reaches_all_pages(window):
    assert window.stack.count() == 4
    for key in ["encrypt", "decrypt", "text", "settings"]:
        window.nav.set_current(key)
        assert window.current_page() is window.pages[key]


# ------------------------------------------------------------- folders and key files


def test_gui_folder_roundtrip(window, qtbot, tmp_path):
    folder = make_folder(tmp_path / "project")
    expected = tree_of(folder)

    enc_page = window.pages["encrypt"]
    enc_page.set_source(folder)
    assert "Folder" in enc_page.items[0].note
    assert enc_page.output_label.text().endswith("project.cbx")
    fill(enc_page, PASSWORD)
    enc_page.action_btn.click()
    finish(qtbot, enc_page)
    encrypted = tmp_path / "project.cbx"
    assert is_cipherbox_file(encrypted)

    shutil.rmtree(folder)
    dec_page = window.pages["decrypt"]
    window.open_path(encrypted)
    assert "encrypted folder" in dec_page.items[0].note
    fill(dec_page, PASSWORD)
    dec_page.action_btn.click()
    finish(qtbot, dec_page)
    assert tree_of(tmp_path / "project") == expected


def test_decrypt_folder_refuses_existing_output(window, tmp_path):
    folder = make_folder(tmp_path / "project")
    encrypt_path(folder, tmp_path / "project.cbx", PASSWORD, params=FAST)

    dec_page = window.pages["decrypt"]
    dec_page.set_source(tmp_path / "project.cbx")  # default output "project" still exists
    fill(dec_page, PASSWORD)
    dec_page.action_btn.click()  # must not start a job or show a blocking dialog
    assert dec_page._job is None
    assert dec_page.items[0].state == "failed" and "already exists" in dec_page.items[0].message
    assert (folder / "one.txt").read_bytes() == b"first"


def test_decrypt_page_rejects_a_directory(window, tmp_path):
    page = window.pages["decrypt"]
    page.set_source(tmp_path)
    assert page.items == []


def test_gui_keyfile_flow(window, qtbot, tmp_path):
    key = tmp_path / "my.key"
    key.write_bytes(os.urandom(48))
    src = tmp_path / "doc.txt"
    src.write_bytes(b"needs two factors")

    enc_page = window.pages["encrypt"]
    enc_page.set_source(src)
    enc_page.keyfile.set_path(key)
    fill(enc_page, PASSWORD)
    enc_page.action_btn.click()
    finish(qtbot, enc_page)

    src.unlink()
    dec_page = window.pages["decrypt"]
    dec_page.set_source(tmp_path / "doc.txt.cbx")
    assert "requires a key file" in dec_page.items[0].note
    fill(dec_page, PASSWORD)
    assert not dec_page.action_btn.isEnabled()
    assert "requires a key file" in dec_page.hint_label.text()

    dec_page.keyfile.set_path(key)
    assert dec_page.action_btn.isEnabled()
    dec_page.action_btn.click()
    finish(qtbot, dec_page)
    assert src.read_bytes() == b"needs two factors"


def test_unneeded_keyfile_is_flagged(window, tmp_path):
    key = tmp_path / "my.key"
    key.write_bytes(os.urandom(16))
    src = tmp_path / "plain.txt"
    src.write_bytes(b"x")
    encrypt_path(src, tmp_path / "plain.txt.cbx", PASSWORD, params=FAST)

    dec_page = window.pages["decrypt"]
    dec_page.set_source(tmp_path / "plain.txt.cbx")
    fill(dec_page, PASSWORD)
    dec_page.keyfile.set_path(key)
    assert not dec_page.action_btn.isEnabled()
    assert "does not use a key file" in dec_page.hint_label.text()
    dec_page.keyfile.clear()
    assert dec_page.action_btn.isEnabled()


def test_keyfile_create_selects_the_new_file_and_never_overwrites(window, tmp_path):
    row = window.pages["encrypt"].keyfile
    target = tmp_path / "new.key"
    row.create_at(target)
    assert row.path() == target and target.stat().st_size == 64
    before = target.read_bytes()
    row.set_path(None)
    row.create_at(target)  # already exists: refused, selection unchanged
    assert row.path() is None and target.read_bytes() == before


# ------------------------------------------------------------------------- batch


def test_batch_roundtrip_of_files_and_a_folder(window, qtbot, tmp_path):
    inputs = tmp_path / "in"
    inputs.mkdir()
    files = []
    for i in range(3):
        f = inputs / f"file{i}.txt"
        f.write_bytes(f"content {i}".encode() * 100)
        files.append(f)
    folder = make_folder(inputs / "folder")
    expected_files = {f.name: f.read_bytes() for f in files}
    expected_tree = tree_of(folder)

    enc = window.pages["encrypt"]
    assert enc.add_sources(files + [folder]) == 4
    assert enc.summary_label.text() == "4 items"
    fill(enc, PASSWORD)
    enc.action_btn.click()
    finish(qtbot, enc)
    assert [i.state for i in enc.items] == ["done"] * 4
    assert enc.status_label.text() == "4 saved"
    assert enc.password.text() == ""

    for f in files:
        f.unlink()
    shutil.rmtree(folder)
    dec = window.pages["decrypt"]
    dec.add_sources([Path(str(p) + ".cbx") for p in files] + [Path(str(folder) + ".cbx")])
    assert len(dec.items) == 4
    fill(dec, PASSWORD)
    dec.action_btn.click()
    finish(qtbot, dec)
    assert dec.status_label.text() == "4 saved"
    assert {f.name: f.read_bytes() for f in files} == expected_files
    assert tree_of(folder) == expected_tree


def test_batch_continues_after_a_failure(window, qtbot, tmp_path):
    made = []
    for name, password in (("a", PASSWORD), ("b", OTHER_PASSWORD), ("c", PASSWORD)):
        src = tmp_path / f"{name}.txt"
        src.write_bytes(name.encode())
        made.append(encrypt_path(src, tmp_path / f"{name}.txt.cbx", password, params=FAST))
        src.unlink()
    dec = window.pages["decrypt"]
    dec.add_sources(made)
    fill(dec, PASSWORD)
    dec.action_btn.click()
    finish(qtbot, dec)

    assert [i.state for i in dec.items] == ["done", "failed", "done"]
    assert "Wrong password" in dec.items[1].message
    assert dec.status_label.text() == "2 saved, 1 failed"
    assert dec.password.text() == PASSWORD  # kept, so the failed file can be retried
    assert (tmp_path / "a.txt").read_bytes() == b"a" and (tmp_path / "c.txt").read_bytes() == b"c"
    assert not (tmp_path / "b.txt").exists()


def test_batch_cancel_stops_everything(window, qtbot, tmp_path):
    files = []
    for i in range(3):
        f = tmp_path / f"f{i}.txt"
        f.write_bytes(b"x")
        files.append(f)
    page = window.pages["encrypt"]
    page.add_sources(files)
    fill(page, PASSWORD)
    page.action_btn.click()
    page.cancel_btn.click()
    finish(qtbot, page)
    assert page.status_label.text().startswith("Cancelled")
    assert [i.state for i in page.items] == ["ready"] * 3
    assert not list(tmp_path.glob("*.cbx")) and not list(tmp_path.glob("*.part"))


def test_duplicates_removal_and_clear(window, tmp_path):
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    a.write_bytes(b"a")
    b.write_bytes(b"b")
    page = window.pages["encrypt"]
    assert page.add_sources([a]) == 1
    assert page.add_sources([a, b]) == 1  # a is already queued
    assert [i.path.name for i in page.items] == ["a.txt", "b.txt"]
    page.queue.row(page.items[0]).remove_btn.click()
    assert [i.path.name for i in page.items] == ["b.txt"]
    assert page.summary_label.text() == "1 item"
    page.clear_btn.click()
    assert page.items == [] and page.summary_label.text() == "Nothing selected"
    assert not page.queue.placeholder.isHidden()


def test_output_folder_and_unique_names(window, qtbot, tmp_path):
    (tmp_path / "d1").mkdir()
    (tmp_path / "d2").mkdir()
    out = tmp_path / "out"
    out.mkdir()
    one, two = tmp_path / "d1" / "a.txt", tmp_path / "d2" / "a.txt"
    one.write_bytes(b"1")
    two.write_bytes(b"2")

    page = window.pages["encrypt"]
    page.add_sources([one, two])
    assert page.output_label.text() == "Next to each source"
    assert [i.output for i in page.items] == [tmp_path / "d1" / "a.txt.cbx", tmp_path / "d2" / "a.txt.cbx"]

    page.set_output_dir(out)
    assert [i.output for i in page.items] == [out / "a.txt.cbx", out / "a.txt (2).cbx"]
    assert page.output_label.text() == str(out) and not page.reset_btn.isHidden()
    fill(page, PASSWORD)
    page.action_btn.click()
    finish(qtbot, page)
    assert (out / "a.txt.cbx").exists() and (out / "a.txt (2).cbx").exists()

    page.reset_btn.click()
    assert page.output_label.text() == "Next to each source" and page.reset_btn.isHidden()


def test_single_item_custom_output_name(window, qtbot, tmp_path):
    src = tmp_path / "a.txt"
    src.write_bytes(b"x")
    page = window.pages["encrypt"]
    page.set_source(src)
    page.set_output_file(tmp_path / "custom.bin")
    assert page.items[0].output == tmp_path / "custom.bin"
    fill(page, PASSWORD)
    page.action_btn.click()
    finish(qtbot, page)
    assert is_cipherbox_file(tmp_path / "custom.bin")


def test_replace_prompt_covers_the_whole_batch(window, qtbot, tmp_path, monkeypatch):
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    for f in (a, b):
        f.write_bytes(b"data")
        Path(str(f) + ".cbx").write_bytes(b"old")
    asked = []
    answer = {"value": False}

    def fake_confirm(parent, title, text, **kwargs):
        asked.append(text)
        return answer["value"]

    monkeypatch.setattr(pages, "confirm", fake_confirm)
    page = window.pages["encrypt"]
    page.add_sources([a, b])
    fill(page, PASSWORD)
    page.action_btn.click()
    assert asked == ["2 output files already exist. Replace them?"]
    assert page._job is None and [i.state for i in page.items] == ["ready", "ready"]
    assert Path(str(a) + ".cbx").read_bytes() == b"old"

    answer["value"] = True
    page.action_btn.click()
    finish(qtbot, page)
    assert is_cipherbox_file(Path(str(a) + ".cbx")) and is_cipherbox_file(Path(str(b) + ".cbx"))


def test_drag_and_drop(window, tmp_path):
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    a.write_bytes(b"a")
    b.write_bytes(b"b")
    folder = make_folder(tmp_path / "dir")

    enc = window.pages["encrypt"]
    enter = FakeEvent([a, folder])
    enc.dragEnterEvent(enter)
    assert enter.accepted
    drop = FakeEvent([a, b, folder])
    enc.dropEvent(drop)
    assert drop.accepted and len(enc.items) == 3

    dec = window.pages["decrypt"]
    only_dir = FakeEvent([folder])
    dec.dragEnterEvent(only_dir)
    assert not only_dir.accepted  # a decrypt page does not accept folders


# ------------------------------------------------------------ verification setting


def test_verify_follows_the_setting(window, qtbot, tmp_path, monkeypatch):
    calls = []

    def fake_encrypt(source, dest, password, **kwargs):
        calls.append(kwargs.get("verify"))
        Path(dest).write_bytes(b"x")
        return dest

    monkeypatch.setattr(pages, "encrypt_path", fake_encrypt)
    page = window.pages["encrypt"]
    one, two = tmp_path / "one.txt", tmp_path / "two.txt"
    one.write_bytes(b"1")
    two.write_bytes(b"2")

    page.set_source(one)
    fill(page, PASSWORD)
    page.action_btn.click()
    finish(qtbot, page)
    assert calls == [True]  # on by default

    window.pages["settings"].verify_toggle.setChecked(False)
    page.set_source(two)
    fill(page, PASSWORD)
    page.action_btn.click()
    finish(qtbot, page)
    assert calls == [True, False]


def test_real_encryption_with_verification_enabled(window, qtbot, tmp_path):
    src = tmp_path / "v.bin"
    src.write_bytes(os.urandom(50_000))
    page = window.pages["encrypt"]
    page.set_source(src)
    fill(page, PASSWORD)
    page.action_btn.click()  # verification is on by default
    finish(qtbot, page)
    assert page.items[0].state == "done" and is_cipherbox_file(tmp_path / "v.bin.cbx")


# ----------------------------------------------- generator, strength meter, auto lock


def test_strength_meter_widget(qtbot):
    meter = StrengthMeter()
    qtbot.addWidget(meter)
    assert not meter.acceptable and meter.label.text() == ""
    meter.set_password("password1")
    assert not meter.acceptable and "Very weak" in meter.label.text()
    meter.set_password(generate_passphrase())
    assert meter.acceptable and meter.label.text().startswith("Strong")
    meter.set_password("")
    assert not meter.acceptable and meter.label.text() == ""


def test_passphrase_dialog(window):
    dialog = PassphraseDialog(window)
    first = dialog.phrase_label.text()
    assert len(first.split("-")) == 6 and "66" in dialog.bits_label.text()
    dialog.count_box.setCurrentIndex(dialog.count_box.findData(8))
    assert len(dialog.phrase_label.text().split("-")) == 8
    before = dialog.phrase_label.text()
    dialog.regenerate_btn.click()
    assert dialog.phrase_label.text() != before
    dialog.copy_btn.click()
    assert QGuiApplication.clipboard().text() == dialog.phrase_label.text()
    dialog.use_btn.click()
    assert dialog.passphrase == dialog.phrase_label.text()
    assert dialog.result() == QDialog.DialogCode.Accepted


class FakeDialog:
    def __init__(self, parent):
        self.passphrase = generate_passphrase()

    def exec(self):
        return True


def test_generate_button_fills_both_fields_on_both_pages(window, monkeypatch):
    monkeypatch.setattr(pages, "PassphraseDialog", FakeDialog)
    monkeypatch.setattr(text_page, "PassphraseDialog", FakeDialog)
    for page in (window.pages["encrypt"], window.pages["text"]):
        page.generate_btn.click()
        assert page.password.text() and page.password.text() == page.confirm_field.text()
        assert page.meter.acceptable


def test_autolock_fires_and_can_be_postponed(qtbot):
    lock = AutoLock()
    fired = []
    lock.lock_requested.connect(lambda: fired.append(1))
    lock.set_timeout_ms(400)
    qtbot.wait(250)
    lock.restart()
    qtbot.wait(250)
    assert fired == []  # postponed, 500 ms have passed since the start but not since the restart
    with qtbot.waitSignal(lock.lock_requested, timeout=3000):
        pass
    lock.set_timeout_ms(0)
    qtbot.wait(100)
    n = len(fired)
    qtbot.wait(500)
    assert len(fired) == n  # switched off


def test_real_input_events_postpone_the_lock(window, qtbot):
    lock = window.autolock
    fired = []
    lock.lock_requested.connect(lambda: fired.append(1))
    lock.set_timeout_ms(600)
    qtbot.wait(400)
    qtbot.keyClick(window.pages["text"].input, Qt.Key.Key_A)
    qtbot.wait(400)
    assert fired == []
    lock.set_timeout_ms(0)


def test_lock_all_clears_secrets_but_never_interrupts_work(window):
    enc, text = window.pages["encrypt"], window.pages["text"]
    enc.password.setText("x")
    enc.confirm_field.setText("x")
    text.input.setPlainText("secret text")
    text.output.setPlainText("decrypted")
    text.password.setText("x")

    enc._job = object()  # pretend a job is running
    window._lock_all()
    assert enc.password.text() == "x" and text.input.toPlainText() == "secret text"
    enc._job = None

    window._lock_all()
    assert enc.password.text() == "" and enc.confirm_field.text() == ""
    assert "Locked" in enc.status_label.text()
    assert text.input.toPlainText() == "" and text.output.toPlainText() == "" and text.password.text() == ""


def test_autolock_follows_the_settings_page(window):
    page = window.pages["settings"]
    assert window.autolock.interval_ms == 5 * 60_000  # default
    page.autolock_box.setCurrentIndex(page.autolock_box.findData(15))
    assert window.autolock.interval_ms == 15 * 60_000
    page.autolock_box.setCurrentIndex(page.autolock_box.findData(0))
    assert window.autolock.interval_ms == 0


def test_settings_are_remembered(window, qtbot):
    page = window.pages["settings"]
    page.verify_toggle.setChecked(False)
    page.autolock_box.setCurrentIndex(page.autolock_box.findData(30))
    other = MainWindow()
    qtbot.addWidget(other)
    assert not other.pages["settings"].verify_enabled()
    assert other.pages["settings"].autolock_minutes() == 30
    assert other.autolock.interval_ms == 30 * 60_000


# ------------------------------------------------------------------- right-click menu


def test_right_click_buttons(window, qtbot, monkeypatch):
    state = {"installed": False, "calls": []}
    module = settings_page.integration
    monkeypatch.setattr(module, "is_supported", lambda: True)
    monkeypatch.setattr(module, "is_installed", lambda: state["installed"])

    def fake_install():
        state["calls"].append("install")
        state["installed"] = True
        return []

    def fake_uninstall():
        state["calls"].append("uninstall")
        state["installed"] = False
        return []

    monkeypatch.setattr(module, "install", fake_install)
    monkeypatch.setattr(module, "uninstall", fake_uninstall)

    page = window.pages["settings"]
    page._refresh_menu_state()
    assert page.add_btn.isEnabled() and not page.remove_btn.isEnabled()
    assert page.menu_status.text() == "Entries are not installed."

    page.add_btn.click()
    qtbot.waitUntil(lambda: page._job is None, timeout=10000)
    assert page.remove_btn.isEnabled() and page.menu_status.text() == "Entries are installed."

    page.remove_btn.click()
    qtbot.waitUntil(lambda: page._job is None, timeout=10000)
    assert state["calls"] == ["install", "uninstall"]
    assert not page.remove_btn.isEnabled()


def test_right_click_error_and_unsupported(window, qtbot, monkeypatch):
    module = settings_page.integration
    page = window.pages["settings"]

    monkeypatch.setattr(module, "is_supported", lambda: True)
    monkeypatch.setattr(module, "is_installed", lambda: False)

    def failing():
        raise module.IntegrationError("disk is read-only")

    monkeypatch.setattr(module, "install", failing)
    page._refresh_menu_state()
    page.add_btn.click()
    qtbot.waitUntil(lambda: page._job is None, timeout=10000)
    assert page.add_btn.isEnabled() and page.menu_status.text() == "Entries are not installed."

    monkeypatch.setattr(module, "is_supported", lambda: False)
    page._refresh_menu_state()
    assert not page.add_btn.isEnabled() and not page.remove_btn.isEnabled()
    assert "Not available" in page.menu_status.text()


# ---------------------------------------------------------------------- text page


def test_text_page_roundtrip(window, qtbot):
    page = window.pages["text"]
    page.input.setPlainText("meet at noon \u2013 bring the documents")
    assert not page.encrypt_btn.isEnabled()  # no password yet
    page.password.setText(PASSWORD)
    page.confirm_field.setText("a different one")
    assert not page.encrypt_btn.isEnabled()  # confirmation does not match
    assert page.decrypt_btn.isEnabled()  # decrypting needs no confirmation
    page.confirm_field.setText(PASSWORD)
    assert page.encrypt_btn.isEnabled()

    page.encrypt_btn.click()
    finish(qtbot, page)
    token = page.output.toPlainText()
    assert token.startswith("cbx1:")
    assert page.password.text() == "" and page.confirm_field.text() == ""
    assert page.copy_btn.isEnabled()
    page.copy_btn.click()
    assert QGuiApplication.clipboard().text() == token

    page.input.setPlainText(token)
    page.password.setText(PASSWORD)
    page.decrypt_btn.click()
    finish(qtbot, page)
    assert page.output.toPlainText() == "meet at noon \u2013 bring the documents"
    assert page._result_is_secret


def test_text_page_refuses_weak_passwords_for_encrypting(window):
    page = window.pages["text"]
    page.input.setPlainText("some text")
    fill(page, "password1")
    assert not page.encrypt_btn.isEnabled() and "stronger" in page.hint_label.text()
    assert page.decrypt_btn.isEnabled()  # a weak password can still decrypt an existing token


def test_text_page_wrong_password_and_clear(window, qtbot):
    from cipherbox.core.crypto import encrypt_text

    token = encrypt_text("hidden", PASSWORD, params=FAST)
    page = window.pages["text"]
    page.input.setPlainText(token)
    page.password.setText("not the password")
    page.decrypt_btn.click()
    finish(qtbot, page)
    assert "Wrong password" in page.status_label.text()
    assert page.output.toPlainText() == ""
    assert not page.encrypt_btn.isHidden() and page.cancel_btn.isHidden()

    page.clear_btn.click()
    assert page.input.toPlainText() == "" and page.status_label.text() == ""


def test_text_page_cancel(window, qtbot):
    page = window.pages["text"]
    page.input.setPlainText("will be cancelled")
    fill(page, PASSWORD)
    page.encrypt_btn.click()
    assert not page.cancel_btn.isHidden()
    page.cancel_btn.click()
    finish(qtbot, page)
    assert page.status_label.text() == "Cancelled"
    assert page.output.toPlainText() == ""


# ------------------------------------------------------------------------ layout


def test_no_page_scrolls_at_the_default_size_even_with_status_text(window, qapp):
    """A wrapped label that gains text must not make a page taller than the window.
    (Regression: oversized text boxes once pushed the Text page 74 px past the window.)"""
    window.resize(920, 780)
    qapp.processEvents()
    for key in ("encrypt", "decrypt", "text", "settings"):
        page = window.pages[key]
        for name in ("status_label", "hint_label"):
            label = getattr(page, name, None)
            if label is not None:
                label.setText("Some status text that a real session could show")
        window.nav.set_current(key)
        qapp.processEvents()
        qapp.processEvents()
        bar = window.stack.currentWidget().verticalScrollBar()
        assert bar.maximum() == 0, f"{key} page scrolls by {bar.maximum()} px"
