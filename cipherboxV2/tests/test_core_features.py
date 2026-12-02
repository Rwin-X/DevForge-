"""Tests for verify-after-encrypt, generators, strength and right-click integration."""

import os
import stat
import sys
from pathlib import Path

import pytest

from cipherbox.core import crypto, generate, integration, strength
from cipherbox.core.crypto import AuthenticationError, FileAccessError, KdfParams, decrypt_path, encrypt_path

FAST = KdfParams(log_n=10, r=8, p=1)
PASSWORD = "correct horse battery"


# ------------------------------------------------------------------------ verify


def test_verify_reports_progress_and_produces_a_valid_file(tmp_path):
    src = tmp_path / "a.bin"
    src.write_bytes(os.urandom(5000))
    seen = []
    enc = encrypt_path(src, tmp_path / "a.bin.cbx", PASSWORD, params=FAST, chunk_size=1024,
                       verify=True, progress=lambda f, m: seen.append((f, m)))
    phases = [m for _, m in seen]
    assert "Encrypting" in phases and "Verifying" in phases
    assert phases.index("Verifying") > max(i for i, m in enumerate(phases) if m == "Encrypting")
    assert seen[-1] == (pytest.approx(1.0), "Verifying")
    assert decrypt_path(enc, tmp_path / "back", PASSWORD).read_bytes() == src.read_bytes()


def test_verify_covers_folders_and_keyfiles(tmp_path):
    folder = tmp_path / "docs"
    (folder / "sub").mkdir(parents=True)
    (folder / "sub" / "x.txt").write_bytes(b"data")
    key = generate.create_keyfile(tmp_path / "k.key")
    enc = encrypt_path(folder, tmp_path / "docs.cbx", PASSWORD, keyfile=key, params=FAST, verify=True)
    assert crypto.inspect(enc).needs_keyfile


@pytest.mark.skipif(not hasattr(os, "pwrite"), reason="needs os.pwrite")
def test_verify_catches_a_corrupted_write_and_leaves_nothing(tmp_path, monkeypatch):
    src = tmp_path / "a.bin"
    src.write_bytes(os.urandom(4000))
    real_fsync = os.fsync

    def corrupting_fsync(fd):
        os.pwrite(fd, b"\xff\xff\xff", crypto.HEADER_SIZE + 5)  # damage the first chunk
        real_fsync(fd)

    monkeypatch.setattr(crypto.os, "fsync", corrupting_fsync)
    with pytest.raises(AuthenticationError, match="Verification failed"):
        encrypt_path(src, tmp_path / "a.bin.cbx", PASSWORD, params=FAST, chunk_size=1024, verify=True)
    assert not (tmp_path / "a.bin.cbx").exists()
    assert not list(tmp_path.glob("*.part"))


@pytest.mark.skipif(not hasattr(os, "pwrite"), reason="needs os.pwrite")
def test_without_verify_the_same_corruption_goes_unnoticed_at_write_time(tmp_path, monkeypatch):
    # This documents why the option exists: only decryption would reveal the damage.
    src = tmp_path / "a.bin"
    src.write_bytes(os.urandom(4000))
    real_fsync = os.fsync
    monkeypatch.setattr(crypto.os, "fsync", lambda fd: (os.pwrite(fd, b"\xff\xff\xff", crypto.HEADER_SIZE + 5), real_fsync(fd)))
    enc = encrypt_path(src, tmp_path / "a.bin.cbx", PASSWORD, params=FAST, chunk_size=1024)
    monkeypatch.undo()
    with pytest.raises(AuthenticationError):
        decrypt_path(enc, tmp_path / "out", PASSWORD)


# --------------------------------------------------------------------- generators


def test_create_keyfile_random_private_and_never_overwrites(tmp_path):
    first = generate.create_keyfile(tmp_path / "one.key")
    second = generate.create_keyfile(tmp_path / "two.key", size=128)
    assert first.stat().st_size == generate.KEYFILE_SIZE and second.stat().st_size == 128
    assert first.read_bytes() != second.read_bytes()
    if os.name != "nt":
        assert stat.S_IMODE(first.stat().st_mode) == 0o600
    before = first.read_bytes()
    with pytest.raises(FileAccessError, match="already exists"):
        generate.create_keyfile(first)
    assert first.read_bytes() == before
    with pytest.raises(ValueError):
        generate.create_keyfile(tmp_path / "tiny.key", size=8)
    with pytest.raises(FileAccessError):
        generate.create_keyfile(tmp_path / "missing_dir" / "x.key")


def test_wordlist_and_passphrases():
    words = generate.wordlist()
    assert len(words) == 2048 and len(set(words)) == 2048
    phrase = generate.generate_passphrase()
    assert len(phrase.split("-")) == generate.DEFAULT_WORDS
    assert all(w in words for w in phrase.split("-"))
    assert generate.generate_passphrase(8, " ").count(" ") == 7
    assert generate.generate_passphrase() != generate.generate_passphrase()
    assert generate.passphrase_bits(6) == pytest.approx(66.0)
    for bad in (generate.MIN_WORDS - 1, generate.MAX_WORDS + 1):
        with pytest.raises(ValueError):
            generate.generate_passphrase(bad)


def test_generated_passphrases_pass_the_strength_rule():
    assert all(strength.assess(generate.generate_passphrase()).acceptable for _ in range(20))


# ---------------------------------------------------------------------- strength


def test_strength_rejects_common_and_accepts_strong():
    weak = strength.assess("password1")
    assert weak.score == 0 and not weak.acceptable and weak.label == "Very weak"
    assert weak.warning or weak.suggestion
    assert strength.assess("x7#Qm!9vL2").acceptable
    assert strength.assess("cipherbox").score <= 1  # the application name is penalised
    empty = strength.assess("")
    assert empty.score == 0 and empty.label == ""


def test_strength_handles_very_long_input():
    result = strength.assess("a1B2c3D4e5F6" * 20)  # 240 characters, above the zxcvbn limit
    assert 0 <= result.score <= 4


def test_strength_fallback_without_zxcvbn(monkeypatch):
    monkeypatch.setitem(sys.modules, "zxcvbn", None)
    assert strength.assess("aaaaaaaa").score <= 1
    assert strength.assess("x7#Qm!9vL2pQ4").acceptable
    assert strength.assess("").label == ""


# -------------------------------------------------------------------- integration


class FakeKey:
    def __init__(self, store, path):
        self.store, self.path = store, path

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeWinreg:
    HKEY_CURRENT_USER = "HKCU"
    REG_SZ = 1

    def __init__(self):
        self.values = {}

    def CreateKey(self, root, path):
        self.values.setdefault(path, None)
        return FakeKey(self, path)

    def SetValueEx(self, key, name, reserved, kind, value):
        assert name == "" and kind == self.REG_SZ
        self.values[key.path] = value

    def DeleteKey(self, root, path):
        if path not in self.values:
            raise FileNotFoundError(path)
        if any(k.startswith(path + "\\") for k in self.values):
            raise OSError("key has subkeys")
        del self.values[path]

    def OpenKey(self, root, path):
        if path not in self.values:
            raise FileNotFoundError(path)
        return FakeKey(self, path)


def test_windows_registry_install_and_uninstall():
    reg = FakeWinreg()
    command = [r"C:\Program Files\Python\pythonw.exe", r"C:\Apps\Cipher Box\launch.pyw"]
    integration.install_windows(command, reg)
    assert integration.installed_windows(reg)
    cmd_key = r"Software\Classes\*\shell\CipherBox\command"
    assert reg.values[cmd_key] == '"C:\\Program Files\\Python\\pythonw.exe" "C:\\Apps\\Cipher Box\\launch.pyw" "%1"'
    assert reg.values[r"Software\Classes\Directory\shell\CipherBox"] == "Encrypt with CipherBox"
    assert "Decrypt with CipherBox" in reg.values.values()
    integration.uninstall_windows(reg)
    assert reg.values == {} and not integration.installed_windows(reg)
    integration.uninstall_windows(reg)  # removing twice is harmless


def test_linux_install_creates_all_entries_and_uninstalls(tmp_path):
    command = ["/opt/my apps/python", "/opt/my apps/launch.pyw"]
    touched = integration.install_linux(command, tmp_path, refresh=False)
    assert len(touched) == 4 and integration.installed_linux(tmp_path)

    desktop = (tmp_path / "applications" / "cipherbox.desktop").read_text()
    assert 'Exec="/opt/my apps/python" "/opt/my apps/launch.pyw" %F' in desktop
    assert "MimeType=application/x-cipherbox;" in desktop
    assert "*.cbx" in (tmp_path / "mime" / "packages" / "application-x-cipherbox.xml").read_text()

    script = tmp_path / "nautilus" / "scripts" / "CipherBox"
    assert script.stat().st_mode & stat.S_IXUSR
    assert "'/opt/my apps/python' '/opt/my apps/launch.pyw' \"$@\"" in script.read_text()
    assert "Actions=cipherbox;" in (tmp_path / "kio" / "servicemenus" / "cipherbox.desktop").read_text()

    removed = integration.uninstall_linux(tmp_path, refresh=False)
    assert len(removed) == 4 and not integration.installed_linux(tmp_path)
    assert integration.uninstall_linux(tmp_path, refresh=False) == []


def test_desktop_exec_quoting_escapes_special_characters():
    line = integration._desktop_exec(['/p/it\'s "odd" $HOME `x` 100%', "launch.pyw"])
    assert line == '"/p/it\'s \\"odd\\" \\$HOME \\`x\\` 100%%" "launch.pyw"'


def test_launch_command_variants(tmp_path):
    script = tmp_path / "launch.pyw"
    script.write_text("pass")
    assert integration.launch_command("/usr/bin/python3", script, gui=False) == ["/usr/bin/python3", str(script)]
    missing = tmp_path / "nope.pyw"
    assert integration.launch_command("/usr/bin/python3", missing, gui=False) == ["/usr/bin/python3", "-m", "cipherbox"]


def test_launch_script_exists_in_the_source_layout():
    assert integration.LAUNCH_SCRIPT.name == "launch.pyw"
    assert integration.LAUNCH_SCRIPT.exists()


def test_wrappers_report_unsupported_platform(monkeypatch):
    monkeypatch.setattr(integration, "platform_name", lambda: "darwin")
    assert not integration.is_supported() and not integration.is_installed()
    with pytest.raises(integration.IntegrationError, match="not available"):
        integration.install()
    with pytest.raises(integration.IntegrationError):
        integration.uninstall()
