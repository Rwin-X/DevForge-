"""Engine, sessions, migrations, backup and restore."""

from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, event, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from ..errors import PromptLabError
from .models import Base, EvaluationCriterion

log = logging.getLogger("promptlab.database")

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent.parent / "migrations"

BUILTIN_CRITERIA = [
    # key, name, description, weight, method
    ("accuracy", "Accuracy", "Factual and task correctness of the response.", 3.0, "reference"),
    ("relevance", "Relevance", "How directly the response addresses the request.", 2.0, "llm_judge"),
    ("clarity", "Clarity", "Readability and unambiguous wording.", 1.0, "llm_judge"),
    ("completeness", "Completeness", "Coverage of everything the task or reference requires.", 2.0, "reference"),
    ("instruction_following", "Instruction Following", "Compliance with explicit rules and format.", 2.0, "rule"),
    ("consistency", "Consistency", "Agreement between repeated runs of the same input.", 1.0, "rule"),
    ("conciseness", "Conciseness", "Absence of unnecessary length.", 1.0, "rule"),
]


class RestoreError(PromptLabError):
    pass


def _sqlite_url(path: Path) -> str:
    return f"sqlite:///{path.as_posix()}"


def make_engine(path: Path) -> Engine:
    engine = create_engine(_sqlite_url(path), connect_args={"check_same_thread": False, "timeout": 15}, future=True)

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_connection, _record):  # noqa: ANN001
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=15000")
        cursor.close()

    return engine


def _alembic_config(engine: Engine):
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.attributes["engine"] = engine
    return cfg


def run_migrations(engine: Engine) -> None:
    """Upgrade to the latest schema. Falls back to create_all only if no migration scripts ship."""
    if not (MIGRATIONS_DIR / "versions").is_dir():
        log.warning("Migration scripts not found; creating tables directly")
        Base.metadata.create_all(engine)
        return
    from alembic import command

    command.upgrade(_alembic_config(engine), "head")


def seed_builtin_criteria(session: Session) -> None:
    existing = set(session.scalars(select(EvaluationCriterion.key)))
    for key, name, description, weight, method in BUILTIN_CRITERIA:
        if key not in existing:
            session.add(EvaluationCriterion(key=key, name=name, description=description, weight=weight,
                                            method=method, min_score=0.0, max_score=10.0, is_builtin=True))


class Database:
    """Owns the engine. Create one per database file."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.engine = make_engine(self.path)
        self._factory = sessionmaker(self.engine, expire_on_commit=False, future=True)

    def initialize(self) -> None:
        run_migrations(self.engine)
        with self.session_scope() as session:
            seed_builtin_criteria(session)

    @contextmanager
    def session_scope(self) -> Iterator[Session]:
        """Transaction boundary: commit on success, roll back on any exception."""
        session = self._factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def close(self) -> None:
        self.engine.dispose()

    def backup(self, destination: Path) -> Path:
        """Consistent copy using SQLite's online backup API (safe while the app is running)."""
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.resolve() == self.path.resolve():
            raise RestoreError("Backup destination must differ from the live database.")
        source = sqlite3.connect(self.path)
        target = sqlite3.connect(destination)
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()
        return destination

    def restore(self, source: Path, safety_dir: Path | None = None) -> Path | None:
        """Replace the live database with a backup. Returns the path of the safety copy.

        The backup is validated first. The current database is copied aside before replacement,
        and migrations run afterwards so older backups are upgraded.
        """
        source = Path(source)
        validate_backup_file(source)
        safety: Path | None = None
        if safety_dir is not None and self.path.exists():
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            safety = self.backup(Path(safety_dir) / f"pre-restore-{stamp}.db")
        self.engine.dispose()
        for suffix in ("-wal", "-shm"):
            sidecar = Path(str(self.path) + suffix)
            if sidecar.exists():
                sidecar.unlink()
        src_conn = sqlite3.connect(source)
        dst_conn = sqlite3.connect(self.path)
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()
        self.initialize()
        return safety


def validate_backup_file(path: Path) -> None:
    """Raise RestoreError unless `path` is an intact SQLite file with the PROMPTLAB tables."""
    if not path.is_file():
        raise RestoreError("Backup file does not exist.")
    try:
        conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        try:
            if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RestoreError("Backup failed the integrity check.")
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            conn.close()
    except sqlite3.DatabaseError:
        raise RestoreError("File is not a valid SQLite database.") from None
    required = {"projects", "prompts", "prompt_versions", "experiment_runs"}
    if not required <= tables:
        raise RestoreError("File is not a PROMPTLAB database.")
