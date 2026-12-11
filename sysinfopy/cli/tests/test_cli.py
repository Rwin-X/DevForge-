"""CLI tests. No Qt required."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from sysinfo_tool import cli

ROOT = Path(__file__).resolve().parent.parent


def run(argv, capsys):
    code = cli.main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_resolve_sections():
    assert cli.resolve_sections(None) == cli.section_keys()
    assert cli.resolve_sections(["all"]) == cli.section_keys()
    assert cli.resolve_sections(["bat", "CPU", "cpu"]) == ["battery", "cpu"]
    with pytest.raises(ValueError):
        cli.resolve_sections(["s"])  # system, storage, sensors
    with pytest.raises(ValueError):
        cli.resolve_sections(["nope"])


def test_render_table_alignment_and_truncation():
    text = cli.render_table(["A", "B"], [["x", 1], ["yy", 22]], right=(1,))
    lines = text.splitlines()
    assert lines[0] == "A    B" and lines[2] == "x    1" and lines[3] == "yy  22"
    narrow = cli.render_table(["H", "LONG"], [["a", "z" * 80]], max_width=30)
    assert max(len(line) for line in narrow.splitlines()) <= 30 and "..." in narrow


def test_default_command_is_report(capsys):
    code, out, _ = run(["-s", "memory"], capsys)
    assert code == 0 and "MEMORY" in out and "Physical memory (RAM)" in out


def test_report_formats(capsys):
    code, out, _ = run(["--json", "-s", "cpu"], capsys)
    data = json.loads(out)
    assert code == 0 and data["sections"][0]["key"] == "cpu"
    code, out, _ = run(["report", "-f", "markdown", "-s", "cpu"], capsys)
    assert "Generated:" in out and "\n\n## CPU" in out and "| Property | Value |" in out


def test_output_file(capsys, tmp_path):
    target = tmp_path / "out.json"
    code, out, err = run(["--json", "-s", "memory", "-o", str(target)], capsys)
    assert code == 0 and out == "" and "Wrote" in err
    assert json.loads(target.read_text(encoding="utf-8"))["sections"][0]["key"] == "memory"


def test_output_file_error_is_reported(capsys, tmp_path):
    code, _, err = run(["-s", "memory", "-o", str(tmp_path / "missing" / "x.txt")], capsys)
    assert code == 1 and "error" in err


def test_unknown_section_exit_code(capsys):
    code, _, err = run(["-s", "nope"], capsys)
    assert code == 2 and "Valid sections" in err


def test_list(capsys):
    code, out, _ = run(["list"], capsys)
    assert code == 0 and "battery" in out and "watch" in out


def test_find(capsys):
    code, out, _ = run(["find", "physical cores", "-s", "cpu"], capsys)
    assert code == 0 and "cpu / Cores / Physical cores" in out
    code, out, _ = run(["find", "zzzz-no-such-value"], capsys)
    assert code == 1 and "No match" in out
    code, out, _ = run(["find", "physical cores", "-s", "cpu", "--json"], capsys)
    assert json.loads(out)[0]["label"] == "Physical cores"


def test_watch_table_and_jsonl(capsys):
    code, out, _ = run(["watch", "-i", "0.2", "-n", "2"], capsys)
    lines = out.splitlines()
    assert code == 0 and lines[0].startswith("TIME") and len(lines) == 3
    code, out, _ = run(["watch", "-i", "0.2", "-n", "2", "-f", "jsonl"], capsys)
    records = [json.loads(line) for line in out.splitlines()]
    assert len(records) == 2 and "cpu_percent" in records[0] and "time" in records[0] and "extra" not in records[0]
    code, out, _ = run(["watch", "-i", "0.2", "-n", "1", "--no-header"], capsys)
    assert len(out.splitlines()) == 1


def test_watch_rejects_bad_interval(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["watch", "-i", "0.01"])
    assert exc.value.code == 2


def test_processes(capsys):
    code, out, _ = run(["processes", "--sort", "mem", "--limit", "3", "--sample", "0.1"], capsys)
    assert code == 0 and "PID" in out and "sorted by mem" in out
    code, out, _ = run(["processes", "--limit", "2", "--sample", "0.1", "-f", "json"], capsys)
    rows = json.loads(out)
    assert len(rows) == 2 and {"pid", "name", "cpu", "rss"} <= set(rows[0])
    code, out, _ = run(["processes", "--sample", "0.1", "--filter", "zzzz-no-such-process"], capsys)
    assert "Showing 0 of 0" in out


def test_connections(capsys):
    code, out, _ = run(["connections", "-f", "json"], capsys)
    assert code == 0 and isinstance(json.loads(out), list)


def test_launcher_runs_without_qt():
    result = subprocess.run(
        [sys.executable, str(ROOT / "sysinfo_cli.py"), "list"], capture_output=True, text=True, timeout=60,
        env={"PATH": "", "PYTHONNOUSERSITE": "", **{k: v for k, v in __import__("os").environ.items() if k != "PYTHONPATH"}},
    )
    assert result.returncode == 0 and "battery" in result.stdout


def test_cli_import_does_not_load_qt():
    code = "import sys; sys.path.insert(0, 'src'); from sysinfo_tool import cli; assert not any(m.startswith('PyQt6') for m in sys.modules)"
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
