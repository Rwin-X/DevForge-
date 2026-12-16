"""File integrity baselines. Standard library only, no Qt imports.

A baseline records the SHA-256 of every file under a folder. Verifying
re-scans the folder and reports modified, added and removed files. With a
passphrase the baseline is authenticated by an HMAC-SHA256 whose key is
derived with scrypt, so editing the baseline file itself is detected.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import stat
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

CHUNK = 1024 * 1024
FORMAT = 1

ProgressFn = Callable[[int, int], None]
CancelFn = Callable[[], bool]


class Cancelled(Exception):
    """Raised when the cancel callback reports True."""


class IntegrityError(Exception):
    """The baseline is malformed or failed authentication."""


@dataclass
class Report:
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    modified: list[str] = field(default_factory=list)
    unchanged: int = 0

    @property
    def clean(self) -> bool:
        return not (self.added or self.removed or self.modified)


def _sha256(path: str, cancel: CancelFn) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(CHUNK):
            if cancel():
                raise Cancelled
            digest.update(chunk)
    return digest.hexdigest()


def scan(
    root: str,
    progress: ProgressFn | None = None,
    cancel: CancelFn | None = None,
    exclude: set[str] | None = None,
    workers: int = 4,
) -> dict[str, dict]:
    """Return {relative/posix/path: {"size": int, "sha256": str | None}}."""
    progress = progress or (lambda *_: None)
    cancel = cancel or (lambda: False)
    exclude = exclude or set()
    if not os.path.isdir(root):
        raise NotADirectoryError(root)

    files: list[tuple[str, int]] = []
    for dirpath, _dirs, names in os.walk(root):
        if cancel():
            raise Cancelled
        for name in names:
            full = os.path.join(dirpath, name)
            if os.path.abspath(full) in exclude:
                continue
            try:
                st = os.lstat(full)
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode):
                files.append((full, st.st_size))

    def work(item: tuple[str, int]):
        full, size = item
        if cancel():
            raise Cancelled
        try:
            return full, size, _sha256(full, cancel)
        except OSError:
            return full, size, None  # unreadable files are recorded, not skipped

    result: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for done, (full, size, digest) in enumerate(pool.map(work, files), 1):
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            result[rel] = {"size": size, "sha256": digest}
            progress(done, len(files))
    return result


def _canonical(body: dict) -> bytes:
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


def _mac(passphrase: str, salt: bytes, body: dict) -> str:
    key = hashlib.scrypt(passphrase.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return hmac.new(key, _canonical(body), "sha256").hexdigest()


def make_manifest(root: str, files: dict[str, dict], passphrase: str = "") -> dict:
    body = {
        "format": FORMAT,
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "root": os.path.abspath(root),
        "files": files,
    }
    auth = None
    if passphrase:
        salt = os.urandom(16)
        auth = {"salt": salt.hex(), "hmac": _mac(passphrase, salt, body)}
    return {"body": body, "auth": auth}


def check_manifest(manifest: dict, passphrase: str = "") -> dict:
    """Validate structure and authentication; return the manifest body."""
    try:
        body, auth = manifest["body"], manifest.get("auth")
        if body["format"] != FORMAT or not isinstance(body["files"], dict):
            raise KeyError("format")
        if auth:
            salt, expected = bytes.fromhex(auth["salt"]), auth["hmac"]
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        raise IntegrityError("Not a valid SealCheck baseline.") from exc

    if auth and not passphrase:
        raise IntegrityError("This baseline is protected; enter its passphrase.")
    if passphrase and not auth:
        raise IntegrityError("A passphrase was given but the baseline is unauthenticated (possible tampering).")
    if auth and not hmac.compare_digest(_mac(passphrase, salt, body), expected):
        raise IntegrityError("Authentication failed: wrong passphrase or the baseline was modified.")
    return body


def write_manifest(path: str, manifest: dict) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=1, sort_keys=True)
    os.replace(tmp, path)


def load_manifest(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as fh:
        try:
            return json.load(fh)
        except ValueError as exc:
            raise IntegrityError("Not a valid SealCheck baseline.") from exc


def compare(old: dict[str, dict], new: dict[str, dict]) -> Report:
    both = old.keys() & new.keys()
    modified = sorted(p for p in both if old[p]["sha256"] != new[p]["sha256"])
    return Report(
        added=sorted(new.keys() - old.keys()),
        removed=sorted(old.keys() - new.keys()),
        modified=modified,
        unchanged=len(both) - len(modified),
    )


def create_baseline(root, out_path, passphrase="", progress=None, cancel=None) -> int:
    files = scan(root, progress, cancel, exclude={os.path.abspath(out_path)})
    write_manifest(out_path, make_manifest(root, files, passphrase))
    return len(files)


def verify(root, manifest_path, passphrase="", progress=None, cancel=None) -> Report:
    body = check_manifest(load_manifest(manifest_path), passphrase)  # fail fast, before scanning
    current = scan(root, progress, cancel, exclude={os.path.abspath(manifest_path)})
    return compare(body["files"], current)


def report_text(report: Report, root: str) -> str:
    lines = [
        f"SealCheck report for {root}",
        f"Generated {datetime.now():%Y-%m-%d %H:%M:%S}",
        f"Unchanged {report.unchanged}, modified {len(report.modified)}, "
        f"added {len(report.added)}, removed {len(report.removed)}",
    ]
    for label, paths in (("MODIFIED", report.modified), ("REMOVED", report.removed), ("ADDED", report.added)):
        lines += [f"{label} {p}" for p in paths]
    return "\n".join(lines) + "\n"
