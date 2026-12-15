"""Duplicate file detection. Pure Python, no Qt imports.

Pipeline (each stage only keeps candidates that still collide):
  1. group files by size
  2. group by hash of the first 64 KB
  3. group by hash of the full content
"""
from __future__ import annotations

import hashlib
import os
import stat
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable

HEAD_BYTES = 64 * 1024
CHUNK_BYTES = 1024 * 1024

ProgressFn = Callable[[str, int, int], None]  # stage, done, total (0 = unknown)
CancelFn = Callable[[], bool]


class Cancelled(Exception):
    """Raised when the cancel callback reports True."""


@dataclass
class DuplicateGroup:
    size: int
    digest: str
    paths: list[str] = field(default_factory=list)

    @property
    def wasted(self) -> int:
        return self.size * (len(self.paths) - 1)


def human_size(num: float) -> str:
    if num < 1024:
        return f"{int(num)} B"
    for unit in ("KB", "MB", "GB"):
        num /= 1024
        if num < 1024:
            return f"{num:.1f} {unit}"
    return f"{num / 1024:.1f} TB"


def _hash(path: str, head_only: bool, cancel: CancelFn) -> str:
    digest = hashlib.blake2b(digest_size=16)
    with open(path, "rb") as fh:
        if head_only:
            digest.update(fh.read(HEAD_BYTES))
        else:
            while chunk := fh.read(CHUNK_BYTES):
                if cancel():
                    raise Cancelled
                digest.update(chunk)
    return digest.hexdigest()


def _collect(root: str, min_size: int, progress: ProgressFn, cancel: CancelFn) -> dict[int, list[str]]:
    by_size: dict[int, list[str]] = defaultdict(list)
    seen: set[tuple[int, int]] = set()  # (device, inode): skip hardlinks to the same data
    count = 0
    for dirpath, _dirs, names in os.walk(root):  # symlinked dirs are not followed
        if cancel():
            raise Cancelled
        for name in names:
            path = os.path.join(dirpath, name)
            try:
                st = os.lstat(path)
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode) or st.st_size < min_size:
                continue
            if st.st_ino:
                key = (st.st_dev, st.st_ino)
                if key in seen:
                    continue
                seen.add(key)
            by_size[st.st_size].append(path)
            count += 1
            if count % 200 == 0:
                progress("Listing files", count, 0)
    return by_size


def find_duplicates(
    root: str,
    min_size: int = 1,
    progress: ProgressFn | None = None,
    cancel: CancelFn | None = None,
) -> list[DuplicateGroup]:
    """Return duplicate groups under root, largest reclaimable space first."""
    progress = progress or (lambda *_: None)
    cancel = cancel or (lambda: False)
    if not os.path.isdir(root):
        raise NotADirectoryError(root)

    by_size = _collect(root, min_size, progress, cancel)
    sized = [(size, paths) for size, paths in by_size.items() if len(paths) > 1]

    # Stage 2: cheap head hash.
    total = sum(len(paths) for _, paths in sized)
    done = 0
    by_head: dict[tuple[int, str], list[str]] = defaultdict(list)
    for size, paths in sized:
        for path in paths:
            if cancel():
                raise Cancelled
            try:
                by_head[(size, _hash(path, True, cancel))].append(path)
            except OSError:
                pass
            done += 1
            progress("Comparing file headers", done, total)

    # Stage 3: full hash, only for files that still collide.
    pending = [(key[0], paths) for key, paths in by_head.items() if len(paths) > 1]
    total = sum(len(paths) for _, paths in pending)
    done = 0
    groups: list[DuplicateGroup] = []
    for size, paths in pending:
        by_digest: dict[str, list[str]] = defaultdict(list)
        for path in paths:
            try:
                by_digest[_hash(path, False, cancel)].append(path)
            except OSError:
                pass
            done += 1
            progress("Hashing content", done, total)
        groups.extend(
            DuplicateGroup(size, digest, sorted(found))
            for digest, found in by_digest.items()
            if len(found) > 1
        )

    groups.sort(key=lambda g: g.wasted, reverse=True)
    return groups


def delete_files(paths: list[str]) -> tuple[list[str], list[str]]:
    """Permanently delete files. Returns (deleted_paths, error_messages)."""
    deleted: list[str] = []
    errors: list[str] = []
    for path in paths:
        try:
            os.remove(path)
            deleted.append(path)
        except OSError as exc:
            errors.append(f"{path}: {exc.strerror or exc}")
    return deleted, errors
