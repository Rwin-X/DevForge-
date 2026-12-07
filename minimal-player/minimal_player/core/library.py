"""Find playable audio files on disk."""
from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterable
from pathlib import Path

AUDIO_EXTENSIONS = frozenset(
    {".mp3", ".flac", ".wav", ".ogg", ".oga", ".opus", ".m4a", ".aac", ".wma"}
)

_DIGITS = re.compile(r"(\d+)")


def is_audio(path: str | os.PathLike) -> bool:
    return Path(path).suffix.lower() in AUDIO_EXTENSIONS


def natural_key(path: Path) -> list:
    """Sort key where '2.mp3' comes before '10.mp3'."""
    parts = _DIGITS.split(str(path).lower())
    return [int(p) if p.isdigit() else p for p in parts]


def scan(
    paths: Iterable[str | os.PathLike],
    check: Callable[[], None] | None = None,
) -> list[Path]:
    """Return audio files from files and folders (folders are walked recursively).

    `check` is called regularly so a caller can cancel a long scan by raising.
    """
    found: dict[Path, None] = {}
    for raw in paths:
        root = Path(raw)
        if root.is_file():
            if is_audio(root):
                found[root] = None
        elif root.is_dir():
            for dirpath, dirnames, filenames in os.walk(root):
                if check:
                    check()
                dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
                for name in filenames:
                    if not name.startswith(".") and is_audio(name):
                        found[Path(dirpath) / name] = None
    return sorted(found, key=natural_key)
