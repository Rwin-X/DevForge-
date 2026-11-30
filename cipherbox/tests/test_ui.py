"""Behavior tests for the CipherBox window. They run the real worker pipeline offscreen."""

import os
from pathlib import Path

import pytest

from cipherbox.core.crypto import is_cipherbox_file
from cipherbox.ui import workers
from cipherbox.ui.main_window import MainWindow
from cipherbox.ui.theme import apply_theme

PASSWORD = "correct horse battery"


@pytest.fixture
def window(qtbot, qapp, tmp_path, monkeypatch):
    apply_theme(qapp)
    workers.install(qapp)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))  # isolate saved settings
    win = MainWindow()
    qtbot.addWidget(win)
    win.show()
    yield win
    workers.cancel_all()


def finish(qtbot, page):
    qtbot.waitUntil(lambda: page._job is None, timeout=20000)


def fill(page, password, confirm=None):
    page.password.setText(password)
    if page.confirm_field is not None:
        page.confirm_field.setText(password if confirm is None else confirm)


def test_encrypt_button_states(window, tmp_path):
    page = window.pages["encrypt"]
    src = tmp_path / "note.txt"
    src.write_bytes(b"hello")
    assert not page.action_btn.isEnabled()  # nothing selected yet

    page.set_source(src)
    assert not page.action_btn.isEnabled()  # no password

    fill(page, "short")
    assert not page.action_btn.isEnabled()
    assert "at least" in page.hint_label.text()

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

    src.unlink()  # so the default decrypt output does not trigger the replace prompt
    dec_page = window.pages["decrypt"]
    window.open_path(encrypted)
    assert window.stack.currentWidget() is dec_page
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
    assert not src.exists()
    assert not list(tmp_path.glob("*.part"))
    # isHidden() is used because the decrypt page is not the visible page in this test
    assert not dec_page.action_btn.isHidden()  # controls are restored after a failure
    assert dec_page.cancel_btn.isHidden()


def test_decrypt_rejects_plain_file(window, tmp_path):
    plain = tmp_path / "plain.txt"
    plain.write_bytes(b"not encrypted")
    page = window.pages["decrypt"]
    page.set_source(plain)
    fill(page, PASSWORD)
    assert not page.action_btn.isEnabled()
    assert "not a CipherBox file" in page.meta_label.text()


def test_cancel_during_key_derivation(window, qtbot, tmp_path):
    src = tmp_path / "c.txt"
    src.write_bytes(b"x" * 1000)
    page = window.pages["encrypt"]
    page.set_source(src)
    fill(page, PASSWORD)
    page.action_btn.click()
    assert page.cancel_btn.isVisible()
    page.cancel_btn.click()
    finish(qtbot, page)
    assert page.status_label.text() == "Cancelled"
    assert not (tmp_path / "c.txt.cbx").exists()
    assert not list(tmp_path.glob("*.part"))


def test_open_path_routes_by_suffix(window, tmp_path):
    plain = tmp_path / "x.txt"
    plain.write_bytes(b"1")
    window.open_path(plain)
    assert window.stack.currentWidget() is window.pages["encrypt"]
    cbx = tmp_path / "y.cbx"
    cbx.write_bytes(b"CBX1" + b"0" * 40)
    window.open_path(cbx)
    assert window.stack.currentWidget() is window.pages["decrypt"]


# ---------------------------------------------------------------- folders, keys, text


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


def test_gui_folder_roundtrip(window, qtbot, tmp_path):
    import shutil

    folder = make_folder(tmp_path / "project")
    expected = tree_of(folder)

    enc_page = window.pages["encrypt"]
    enc_page.set_source(folder)
    assert "Folder" in enc_page.meta_label.text()
    assert enc_page.output_label.text().endswith("project.cbx")
    fill(enc_page, PASSWORD)
    enc_page.action_btn.click()
    finish(qtbot, enc_page)
    encrypted = tmp_path / "project.cbx"
    assert is_cipherbox_file(encrypted)

    shutil.rmtree(folder)
    dec_page = window.pages["decrypt"]
    window.open_path(encrypted)
    assert "encrypted folder" in dec_page.meta_label.text()
    fill(dec_page, PASSWORD)
    dec_page.action_btn.click()
    finish(qtbot, dec_page)
    assert tree_of(tmp_path / "project") == expected


def test_decrypt_folder_refuses_existing_output(window, qtbot, tmp_path):
    folder = make_folder(tmp_path / "project")
    enc_page = window.pages["encrypt"]
    enc_page.set_source(folder)
    fill(enc_page, PASSWORD)
    enc_page.action_btn.click()
    finish(qtbot, enc_page)

    dec_page = window.pages["decrypt"]
    dec_page.set_source(tmp_path / "project.cbx")  # default output "project" still exists
    fill(dec_page, PASSWORD)
    dec_page.action_btn.click()  # must not start a job or show a blocking dialog
    assert dec_page._job is None
    assert (folder / "one.txt").read_bytes() == b"first"


def test_decrypt_page_rejects_a_directory(window, tmp_path):
    page = window.pages["decrypt"]
    page.set_source(tmp_path)
    assert page._source is None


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
    assert "requires a key file" in dec_page.meta_label.text()
    fill(dec_page, PASSWORD)
    assert not dec_page.action_btn.isEnabled()
    assert "requires a key file" in dec_page.hint_label.text()

    dec_page.keyfile.set_path(key)
    assert dec_page.action_btn.isEnabled()
    dec_page.action_btn.click()
    finish(qtbot, dec_page)
    assert src.read_bytes() == b"needs two factors"


def test_unneeded_keyfile_is_flagged(window, qtbot, tmp_path):
    key = tmp_path / "my.key"
    key.write_bytes(os.urandom(16))
    src = tmp_path / "plain.txt"
    src.write_bytes(b"x")
    enc_page = window.pages["encrypt"]
    enc_page.set_source(src)
    fill(enc_page, PASSWORD)
    enc_page.action_btn.click()
    finish(qtbot, enc_page)

    dec_page = window.pages["decrypt"]
    dec_page.set_source(tmp_path / "plain.txt.cbx")
    fill(dec_page, PASSWORD)
    dec_page.keyfile.set_path(key)
    assert not dec_page.action_btn.isEnabled()
    assert "does not use a key file" in dec_page.hint_label.text()
    dec_page.keyfile.clear()
    assert dec_page.action_btn.isEnabled()


def test_text_page_roundtrip(window, qtbot):
    from PyQt6.QtGui import QGuiApplication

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


def test_text_page_wrong_password_and_clear(window, qtbot):
    from cipherbox.core.crypto import encrypt_text

    token = encrypt_text("hidden", PASSWORD)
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


def test_nav_reaches_all_pages(window):
    for index, key in enumerate(["encrypt", "decrypt", "text"]):
        window.nav.set_current(key)
        assert window.stack.currentIndex() == index
