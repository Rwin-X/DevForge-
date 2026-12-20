"""Application paths and constants. No Qt imports."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "PROMPTLAB"
APP_DIR_NAME = "PromptLab"
DB_FILE_NAME = "promptlab.db"
ENV_DATA_DIR = "PROMPTLAB_DATA_DIR"
ENV_DB_PATH = "PROMPTLAB_DB_PATH"


def default_data_dir() -> Path:
    """Per-user data directory. Overridable with PROMPTLAB_DATA_DIR."""
    override = os.environ.get(ENV_DATA_DIR)
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return (base / APP_DIR_NAME).resolve()


@dataclass(frozen=True)
class AppPaths:
    data_dir: Path
    db_path: Path

    @property
    def log_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def backup_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def export_dir(self) -> Path:
        return self.data_dir / "exports"

    def ensure(self) -> None:
        for folder in (self.data_dir, self.log_dir, self.backup_dir, self.export_dir, self.db_path.parent):
            folder.mkdir(parents=True, exist_ok=True)


def resolve_paths(db_override: str | os.PathLike[str] | None = None, data_dir: Path | None = None) -> AppPaths:
    """Resolve data and database locations. Priority: argument, env var, default."""
    root = data_dir or default_data_dir()
    chosen = db_override or os.environ.get(ENV_DB_PATH)
    db_path = Path(chosen).expanduser().resolve() if chosen else root / DB_FILE_NAME
    return AppPaths(data_dir=root, db_path=db_path)
