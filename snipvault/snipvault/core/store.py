"""SQLite snippet store with FTS5 search and a LIKE fallback. Standard library only."""
from __future__ import annotations

import json
import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS snippets (
    id      INTEGER PRIMARY KEY,
    title   TEXT NOT NULL,
    tags    TEXT NOT NULL DEFAULT '',
    body    TEXT NOT NULL DEFAULT '',
    updated REAL NOT NULL
);
"""

FTS_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS snippets_fts USING fts5(
    title, tags, body, content='snippets', content_rowid='id', tokenize='unicode61'
);
CREATE TRIGGER IF NOT EXISTS snippets_ai AFTER INSERT ON snippets BEGIN
    INSERT INTO snippets_fts(rowid, title, tags, body) VALUES (new.id, new.title, new.tags, new.body);
END;
CREATE TRIGGER IF NOT EXISTS snippets_ad AFTER DELETE ON snippets BEGIN
    INSERT INTO snippets_fts(snippets_fts, rowid, title, tags, body)
    VALUES ('delete', old.id, old.title, old.tags, old.body);
END;
CREATE TRIGGER IF NOT EXISTS snippets_au AFTER UPDATE ON snippets BEGIN
    INSERT INTO snippets_fts(snippets_fts, rowid, title, tags, body)
    VALUES ('delete', old.id, old.title, old.tags, old.body);
    INSERT INTO snippets_fts(rowid, title, tags, body) VALUES (new.id, new.title, new.tags, new.body);
END;
"""


@dataclass(frozen=True)
class Snippet:
    id: int
    title: str
    tags: str
    body: str
    updated: float


def default_db_path() -> str:
    folder = Path.home() / ".snipvault"
    folder.mkdir(parents=True, exist_ok=True)
    return str(folder / "snippets.db")


def normalize_tags(raw: str) -> str:
    return ", ".join(dict.fromkeys(t for t in re.split(r"[,\s]+", raw.lower()) if t))


class Store:
    def __init__(self, path: str = ":memory:", fts: bool = True) -> None:
        self._db = sqlite3.connect(path)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(SCHEMA)
        self.fts = fts and self._setup_fts()

    def _setup_fts(self) -> bool:
        try:
            self._db.executescript(FTS_SCHEMA)
        except sqlite3.OperationalError:  # SQLite built without FTS5
            return False
        return True

    def add(self, title: str, tags: str, body: str) -> Snippet:
        with self._db:
            cur = self._db.execute(
                "INSERT INTO snippets (title, tags, body, updated) VALUES (?, ?, ?, ?)",
                (title, normalize_tags(tags), body, time.time()),
            )
        return self.get(cur.lastrowid)

    def update(self, snippet_id: int, title: str, tags: str, body: str) -> Snippet:
        with self._db:
            self._db.execute(
                "UPDATE snippets SET title = ?, tags = ?, body = ?, updated = ? WHERE id = ?",
                (title, normalize_tags(tags), body, time.time(), snippet_id),
            )
        return self.get(snippet_id)

    def delete(self, snippet_id: int) -> None:
        with self._db:
            self._db.execute("DELETE FROM snippets WHERE id = ?", (snippet_id,))

    def get(self, snippet_id: int) -> Snippet | None:
        row = self._db.execute("SELECT * FROM snippets WHERE id = ?", (snippet_id,)).fetchone()
        return Snippet(**dict(row)) if row else None

    def search(self, query: str = "") -> list[Snippet]:
        """All words must match as prefixes in title, tags or body. Empty query lists everything."""
        tokens = re.findall(r"\w+", query)
        if not tokens:
            rows = self._db.execute("SELECT * FROM snippets ORDER BY updated DESC, id DESC").fetchall()
        elif self.fts:
            match = " ".join(f'"{t}"*' for t in tokens)  # quoted, so user input cannot break FTS syntax
            rows = self._db.execute(
                "SELECT s.* FROM snippets_fts JOIN snippets s ON s.id = snippets_fts.rowid "
                "WHERE snippets_fts MATCH ? ORDER BY bm25(snippets_fts)",
                (match,),
            ).fetchall()
        else:
            clause = " AND ".join(
                "(title || ' ' || tags || ' ' || body) LIKE ? ESCAPE '\\'" for _ in tokens
            )
            rows = self._db.execute(
                f"SELECT * FROM snippets WHERE {clause} ORDER BY updated DESC, id DESC",
                [f"%{t.replace('_', chr(92) + '_')}%" for t in tokens],
            ).fetchall()
        return [Snippet(**dict(r)) for r in rows]

    def export_json(self, path: str) -> int:
        items = [{"title": s.title, "tags": s.tags, "body": s.body} for s in self.search()]
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(items, fh, indent=1, ensure_ascii=False)
        return len(items)

    def import_json(self, path: str) -> int:
        """Add snippets from a JSON list, skipping exact (title, body) duplicates."""
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, list):
            raise ValueError("Expected a JSON list of snippets.")
        seen = {(s.title, s.body) for s in self.search()}
        added = 0
        for item in data:
            if not isinstance(item, dict) or not isinstance(item.get("title"), str):
                continue
            title, body = item["title"], str(item.get("body", ""))
            if (title, body) in seen:
                continue
            self.add(title, str(item.get("tags", "")), body)
            seen.add((title, body))
            added += 1
        return added

    def close(self) -> None:
        self._db.close()
