"""Shared-folder storage: safe names, listing, atomic uploads. No Qt imports."""
from __future__ import annotations

import os
import re
import secrets
import shutil
import stat
import threading
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

CHUNK = 256 * 1024
MAX_NAME_BYTES = 200
_FORBIDDEN = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]')
_RESERVED = {"con", "prn", "aux", "nul",
             *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


class StorageError(Exception):
    """A request the store refuses: bad name, missing file, no space."""


@dataclass(frozen=True)
class FileEntry:
    name: str
    size: int
    mtime: float


def human_size(n: float) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{int(size)} B" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def _truncate(name: str) -> str:
    if len(name.encode()) <= MAX_NAME_BYTES:
        return name
    stem, ext = os.path.splitext(name)
    ext = ext[:20]
    budget = MAX_NAME_BYTES - len(ext.encode())
    stem = stem.encode()[:budget].decode(errors="ignore")
    return (stem or "file") + ext


def sanitize_name(raw: str) -> str:
    """Turn a client-supplied name into a safe single path component."""
    name = unicodedata.normalize("NFC", raw or "")
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = _FORBIDDEN.sub("_", name).strip().strip(".").strip()
    if not name:
        raise StorageError("Invalid file name")
    if name.split(".", 1)[0].lower() in _RESERVED:
        name = "_" + name
    return _truncate(name)


def is_safe_lookup(name: str) -> bool:
    """True when `name` can address a file directly inside the shared folder."""
    if not name or name.startswith(".") or name.endswith((".", " ")):
        return False
    if _FORBIDDEN.search(name):
        return False
    return name.split(".", 1)[0].lower() not in _RESERVED


class FileStore:
    def __init__(self, root: Path | str):
        self._lock = threading.Lock()
        self._root = Path()
        self.set_root(root)

    @property
    def root(self) -> Path:
        return self._root

    def set_root(self, root: Path | str) -> None:
        path = Path(root).expanduser()
        path.mkdir(parents=True, exist_ok=True)
        self._root = path.resolve()
        self.cleanup_partials()

    def cleanup_partials(self) -> None:
        try:
            with os.scandir(self._root) as it:
                for entry in it:
                    if entry.name.startswith(".upload-") and entry.name.endswith(".part"):
                        try:
                            os.unlink(entry.path)
                        except OSError:
                            pass
        except OSError:
            pass

    def list(self) -> list[FileEntry]:
        out: list[FileEntry] = []
        with os.scandir(self._root) as it:
            for entry in it:
                if entry.name.startswith("."):
                    continue
                try:
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                out.append(FileEntry(entry.name, st.st_size, st.st_mtime))
        out.sort(key=lambda f: f.mtime, reverse=True)
        return out

    def usage(self) -> tuple[int, int]:
        files = self.list()
        return len(files), sum(f.size for f in files)

    def free_bytes(self) -> int:
        return shutil.disk_usage(self._root).free

    def path_for(self, name: str) -> Path:
        """Resolve an existing regular file by exact name. Symlinks are refused."""
        if not is_safe_lookup(name):
            raise StorageError("Invalid file name")
        path = self._root / name
        try:
            mode = path.lstat().st_mode
        except OSError:
            raise FileNotFoundError(name) from None
        if not stat.S_ISREG(mode):
            raise FileNotFoundError(name)
        return path

    def delete(self, name: str) -> None:
        self.path_for(name).unlink()

    def new_partial(self) -> Path:
        return self._root / f".upload-{secrets.token_hex(8)}.part"

    def _unique(self, name: str) -> Path:
        stem, ext = os.path.splitext(name)
        candidate, i = name, 1
        while os.path.lexists(self._root / candidate):
            candidate = f"{stem} ({i}){ext}"
            i += 1
        return self._root / candidate

    def commit(self, partial: Path, raw_name: str) -> Path:
        """Atomically move a finished partial file into place under a unique name."""
        name = sanitize_name(raw_name)
        with self._lock:
            target = self._unique(name)
            os.replace(partial, target)
        return target

    def import_file(self, src: Path | str, on_chunk: Optional[Callable[[int], None]] = None,
                    check: Optional[Callable[[], None]] = None) -> Path:
        src = Path(src)
        if not src.is_file():
            raise StorageError(f"Not a file: {src.name}")
        partial = self.new_partial()
        try:
            _copy(src, partial, on_chunk, check)
            return self.commit(partial, src.name)
        except BaseException:
            partial.unlink(missing_ok=True)
            raise

    def export_file(self, name: str, dest: Path | str,
                    on_chunk: Optional[Callable[[int], None]] = None,
                    check: Optional[Callable[[], None]] = None) -> Path:
        src = self.path_for(name)
        dest = Path(dest)
        tmp = dest.with_name(dest.name + ".part")
        try:
            _copy(src, tmp, on_chunk, check)
            os.replace(tmp, dest)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        return dest


def _copy(src: Path, dst: Path, on_chunk, check) -> None:
    with src.open("rb") as r, dst.open("wb") as w:
        while True:
            if check:
                check()
            chunk = r.read(CHUNK)
            if not chunk:
                break
            w.write(chunk)
            if on_chunk:
                on_chunk(len(chunk))
