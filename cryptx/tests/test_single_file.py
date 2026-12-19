import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SINGLE = ROOT / "cryptx_standalone.py"


def run(*args, env, cwd):
    return subprocess.run([sys.executable, str(SINGLE), *args], env=env, cwd=cwd,
                          capture_output=True, text=True)


def test_single_file_roundtrip(tmp_path):
    env = dict(os.environ, CRYPTX_HOME=str(tmp_path / "home"),
               CRYPTX_PASSWORD="single file test password",
               CRYPTX_MASTER_PASSWORD="single file master")
    (tmp_path / "a.txt").write_bytes(b"x" * 5000)
    assert run("enc", "-q", "a.txt", env=env, cwd=tmp_path).returncode == 0
    (tmp_path / "a.txt").unlink()
    assert run("dec", "-q", "a.txt.cryx", env=env, cwd=tmp_path).returncode == 0
    assert (tmp_path / "a.txt").read_bytes() == b"x" * 5000
    assert run("keys", "gen", "k", env=env, cwd=tmp_path).returncode == 0
    assert run("--version", env=env, cwd=tmp_path).stdout.startswith("cryptx ")


def test_single_file_is_up_to_date():
    r = subprocess.run([sys.executable, str(ROOT / "packaging" / "make_single_file.py"), "--check"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout
