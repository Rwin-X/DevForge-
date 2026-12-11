"""Low-level helpers for reading system sources safely. Pure Python, no Qt."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

IS_LINUX = sys.platform.startswith("linux")
IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"


def read_text(path: str, max_bytes: int = 65536) -> str | None:
    """Read a small text file; return None when missing or unreadable."""
    try:
        with open(path, "rb") as handle:
            data = handle.read(max_bytes)
    except OSError:
        return None
    text = data.decode("utf-8", errors="replace").strip().replace("\x00", "")
    return text or None


def read_number(path: str) -> float | None:
    text = read_text(path, 64)
    if text is None:
        return None
    try:
        return float(text.split()[0])
    except (ValueError, IndexError):
        return None


def read_int(path: str) -> int | None:
    value = read_number(path)
    return None if value is None else int(value)


def run_command(args: list[str], timeout: float = 8.0, env_extra: dict[str, str] | None = None) -> str | None:
    """Run an external program without a shell. Return stripped stdout or None."""
    executable = shutil.which(args[0])
    if executable is None:
        return None
    env = dict(os.environ)
    env.update(env_extra or {})
    kwargs: dict = {}
    if IS_WINDOWS:
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        done = subprocess.run(
            [executable, *args[1:]],
            capture_output=True,
            timeout=timeout,
            env=env,
            stdin=subprocess.DEVNULL,
            **kwargs,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    text = done.stdout.decode("utf-8", errors="replace").strip()
    return text or None


def powershell_json(script: str, timeout: float = 25.0):
    """Evaluate a PowerShell expression and return its JSON-decoded result."""
    wrapped = (
        "$ErrorActionPreference='SilentlyContinue';"
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
        f"({script}) | ConvertTo-Json -Depth 5 -Compress"
    )
    out = run_command(
        ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", wrapped],
        timeout=timeout,
    )
    if not out:
        return None
    try:
        return json.loads(out)
    except ValueError:
        return None


def as_list(value) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def parse_key_value(text: str | None, sep: str = ":") -> dict[str, str]:
    """Parse 'Key: value' lines. The first occurrence of a key wins."""
    result: dict[str, str] = {}
    for line in (text or "").splitlines():
        if sep not in line:
            continue
        key, _, value = line.partition(sep)
        key = key.strip()
        if key and key not in result:
            result[key] = value.strip()
    return result


def to_signed64(value: int) -> int:
    """Convert an unsigned 64-bit value (as printed by ioreg) to signed."""
    return value - (1 << 64) if value >= (1 << 63) else value


def is_elevated() -> bool:
    """True when the process runs as root or as a Windows administrator."""
    try:
        if IS_WINDOWS:
            import ctypes

            return bool(ctypes.windll.shell32.IsUserAnAdmin())  # type: ignore[attr-defined]
        return os.geteuid() == 0
    except (AttributeError, OSError):
        return False
