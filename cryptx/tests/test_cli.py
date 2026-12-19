import os

import pytest

from cryptx.cli import main


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("CRYPTX_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CRYPTX_PASSWORD", "correct horse battery staple")
    monkeypatch.setenv("CRYPTX_MASTER_PASSWORD", "master-pass-123")


def test_file_password_roundtrip(tmp_path):
    f = tmp_path / "a.txt"
    f.write_bytes(os.urandom(3000))
    orig = f.read_bytes()
    assert main(["enc", "-q", str(f)]) == 0
    f.unlink()
    assert main(["dec", "-q", str(tmp_path / "a.txt.cryx")]) == 0
    assert f.read_bytes() == orig


def test_refuses_overwrite(tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("x")
    assert main(["enc", "-q", str(f)]) == 0
    assert main(["enc", "-q", str(f)]) == 1
    assert main(["enc", "-q", "-f", str(f)]) == 0


def test_wrong_password_leaves_no_output(tmp_path, monkeypatch):
    f = tmp_path / "a.txt"
    f.write_text("secret")
    main(["enc", "-q", str(f)])
    f.unlink()
    monkeypatch.setenv("CRYPTX_PASSWORD", "wrong")
    assert main(["dec", "-q", str(tmp_path / "a.txt.cryx")]) == 1
    assert not f.exists()
    assert not list(tmp_path.glob(".cryptx-*"))


def test_vault_keys_and_chacha(tmp_path):
    assert main(["keys", "gen", "k1"]) == 0
    f = tmp_path / "d.bin"
    f.write_bytes(b"hello" * 1000)
    assert main(["enc", "-q", "-c", "chacha", "-k", "k1", str(f)]) == 0
    f.unlink()
    assert main(["dec", "-q", "-k", "k1", str(tmp_path / "d.bin.cryx")]) == 0
    assert f.read_bytes() == b"hello" * 1000


def test_rsa_vault_and_export(tmp_path):
    assert main(["keys", "gen", "r1", "-t", "rsa", "-b", "2048"]) == 0
    pub = tmp_path / "r1.pub.pem"
    assert main(["keys", "export", "r1", "--public", "-o", str(pub)]) == 0
    f = tmp_path / "m.txt"
    f.write_text("for your eyes")
    assert main(["enc", "-q", "-K", str(pub), str(f)]) == 0
    f.unlink()
    assert main(["dec", "-q", "-k", "r1", str(tmp_path / "m.txt.cryx")]) == 0
    assert f.read_text() == "for your eyes"


def test_directory(tmp_path):
    d = tmp_path / "proj"
    d.mkdir()
    (d / "x.txt").write_text("1")
    assert main(["enc", "-q", str(d)]) == 0
    assert (tmp_path / "proj.tar.gz.cryx").exists()
    assert main(["dec", "-q", str(tmp_path / "proj.tar.gz.cryx")]) == 0
    assert (tmp_path / "proj.tar.gz").exists()


def test_text_token(capsysbinary):
    assert main(["enc", "-t", "salam donya"]) == 0
    token = capsysbinary.readouterr().out.decode().strip()
    assert main(["dec", "-t", token]) == 0
    assert capsysbinary.readouterr().out == b"salam donya"


def test_keys_import_export_roundtrip(tmp_path):
    assert main(["keys", "gen", "k1"]) == 0
    out = tmp_path / "k1.key"
    assert main(["keys", "export", "k1", "-o", str(out)]) == 0
    assert main(["keys", "import", "k2", str(out)]) == 0
    f = tmp_path / "z"
    f.write_text("z")
    assert main(["enc", "-q", "-k", "k1", str(f)]) == 0
    f.unlink()
    assert main(["dec", "-q", "-k", "k2", str(tmp_path / "z.cryx")]) == 0
    assert main(["keys", "delete", "k1", "-y"]) == 0
    assert main(["keys", "list"]) == 0
