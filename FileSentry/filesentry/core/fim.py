"""File integrity logic: scan, compare, persist. No Qt imports."""
from __future__ import annotations

import hashlib
import json
import os
import stat
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class Entry:
    sha256: str
    size: int
    mode: int
    uid: int
    gid: int


@dataclass(frozen=True)
class Change:
    kind: str       # modified | removed | added | metadata | unreadable
    path: str
    severity: str   # critical | warning
    detail: str
    fingerprint: str


def describe(path: str, check=lambda: None) -> Entry | None:
    """Return the state of a regular file or symlink; None for other file types."""
    info = os.lstat(path)
    digest = hashlib.sha256()
    if stat.S_ISLNK(info.st_mode):
        digest.update(os.fsencode(os.readlink(path)))
    elif stat.S_ISREG(info.st_mode):
        with open(path, "rb") as handle:
            while chunk := handle.read(1 << 20):
                check()
                digest.update(chunk)
    else:
        return None
    return Entry(digest.hexdigest(), info.st_size, info.st_mode, info.st_uid, info.st_gid)


def scan(targets: list[str], exclude: str = "", check=lambda: None):
    """Hash every target. Returns (entries, errors); errors map path -> reason."""
    entries: dict[str, Entry] = {}
    errors: dict[str, str] = {}
    skip = os.path.abspath(exclude) if exclude else None

    def add(path: str) -> None:
        check()
        try:
            entry = describe(path, check)
        except FileNotFoundError:
            return
        except OSError as exc:
            errors[path] = exc.strerror or str(exc)
            return
        if entry:
            entries[path] = entry

    def walk_error(exc: OSError) -> None:
        if not isinstance(exc, FileNotFoundError):
            errors[exc.filename] = exc.strerror or str(exc)

    for target in map(os.path.abspath, targets):
        if os.path.isdir(target) and not os.path.islink(target):
            for root, dirs, files in os.walk(target, onerror=walk_error):
                dirs[:] = [d for d in dirs if os.path.join(root, d) != skip]
                links = [d for d in dirs if os.path.islink(os.path.join(root, d))]
                if root != skip:
                    for name in files + links:
                        add(os.path.join(root, name))
        else:
            add(target)
    return entries, errors


def compare(baseline: dict[str, Entry], entries: dict[str, Entry], errors: dict[str, str]) -> list[Change]:
    changes = []
    blocked = tuple(p.rstrip(os.sep) + os.sep for p in errors)
    for path in sorted(baseline.keys() | entries.keys() | errors.keys()):
        old, new = baseline.get(path), entries.get(path)
        if path in errors or (old and not new and path.startswith(blocked)):
            reason = errors.get(path, "Parent directory is not readable")
            changes.append(Change("unreadable", path, "critical", reason, reason))
        elif old and not new:
            changes.append(Change("removed", path, "critical", "File no longer exists", "gone"))
        elif new and not old:
            changes.append(Change("added", path, "warning", f"New file, {new.size} bytes", new.sha256))
        elif old and new and old.sha256 != new.sha256:
            detail = f"{old.sha256[:12]} -> {new.sha256[:12]}, {old.size} -> {new.size} bytes"
            changes.append(Change("modified", path, "critical", detail, f"{new.sha256}:{new.mode}"))
        elif old and new and (old.mode, old.uid, old.gid) != (new.mode, new.uid, new.gid):
            detail = (f"mode {stat.filemode(old.mode)} -> {stat.filemode(new.mode)}, "
                      f"owner {old.uid}:{old.gid} -> {new.uid}:{new.gid}")
            changes.append(Change("metadata", path, "warning", detail, detail))
    return changes


def write_json(path: Path, data) -> None:
    """Atomic write, readable by the current user only."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = path.with_suffix(".tmp")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    os.replace(temp, path)


def save_baseline(path: Path, targets: list[str], entries: dict[str, Entry]) -> None:
    write_json(path, {"targets": targets, "files": {p: asdict(e) for p, e in entries.items()}})


def load_baseline(path: Path):
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["targets"], {p: Entry(**e) for p, e in data["files"].items()}
