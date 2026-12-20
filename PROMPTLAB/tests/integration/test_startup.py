import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def run_app(tmp_path, *extra):
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONPATH": str(ROOT / "src")}
    return subprocess.run([sys.executable, str(ROOT / "main.py"), "--data-dir", str(tmp_path), "--smoke-test", *extra],
                          capture_output=True, text=True, timeout=90, env=env, cwd=ROOT)


def test_application_starts_and_exits_cleanly(tmp_path):
    result = run_app(tmp_path)
    assert result.returncode == 0, result.stderr[-800:]
    assert "Traceback" not in result.stderr
    assert (tmp_path / "promptlab.db").is_file() and (tmp_path / "logs" / "promptlab.log").is_file()
    assert "Starting PROMPTLAB" in (tmp_path / "logs" / "promptlab.log").read_text()


def test_second_start_reuses_existing_database(tmp_path):
    assert run_app(tmp_path).returncode == 0
    from promptlab.core.config import AppPaths
    from promptlab.core.context import build_context
    from promptlab.core.secrets import MemorySecretStore
    ctx = build_context(AppPaths(tmp_path, tmp_path / "promptlab.db"), MemorySecretStore())
    ctx.projects.create("persisted")
    ctx.close()
    assert run_app(tmp_path).returncode == 0
    ctx = build_context(AppPaths(tmp_path, tmp_path / "promptlab.db"), MemorySecretStore())
    assert [p.name for p in ctx.projects.list()] == ["persisted"]
    ctx.close()


def test_db_override_argument(tmp_path):
    custom = tmp_path / "elsewhere" / "custom.db"
    result = run_app(tmp_path, "--db", str(custom))
    assert result.returncode == 0 and custom.is_file()
