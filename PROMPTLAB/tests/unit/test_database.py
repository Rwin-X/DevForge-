import sqlite3

import pytest
from sqlalchemy import text

from promptlab.core.database.models import Project
from promptlab.core.database.session import Database, RestoreError, validate_backup_file


def test_migrations_create_schema_and_seed_criteria(ctx):
    keys = {c.key for c in ctx.evaluation.list_criteria()}
    assert {"accuracy", "relevance", "clarity", "completeness", "instruction_following", "consistency", "conciseness"} <= keys


def test_foreign_keys_enforced_and_cascade(ctx, project, prompt):
    with ctx.db.session_scope() as s:
        assert s.execute(text("PRAGMA foreign_keys")).scalar() == 1
    ctx.projects.delete(project.id, force=True)
    assert ctx.prompts.list_prompts() == []


def test_transaction_rolls_back_on_error(ctx):
    with pytest.raises(RuntimeError):
        with ctx.db.session_scope() as s:
            s.add(Project(name="temp"))
            s.flush()
            raise RuntimeError("boom")
    assert all(p.name != "temp" for p in ctx.projects.list())


def test_backup_and_restore_roundtrip(ctx, project, tmp_path):
    backup = ctx.db.backup(tmp_path / "b" / "backup.db")
    ctx.projects.create("added after backup")
    safety = ctx.db.restore(backup, tmp_path / "safety")
    names = {p.name for p in ctx.projects.list()}
    assert names == {"Test project"}
    assert safety is not None and safety.exists()


def test_restore_rejects_garbage(tmp_path):
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a database at all" * 10)
    with pytest.raises(RestoreError):
        validate_backup_file(bad)
    other = tmp_path / "other.db"
    sqlite3.connect(other).execute("create table x(a)").connection.close()
    with pytest.raises(RestoreError):
        validate_backup_file(other)


def test_backup_to_live_path_refused(ctx):
    with pytest.raises(RestoreError):
        ctx.db.backup(ctx.db.path)
