"""SQLite persistence: tasks, notes, links, focus sessions and full-text search."""
from __future__ import annotations

import re
import sqlite3
import threading
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from pathlib import Path

from .models import Note, SearchHit, Task
from .parsing import extract_tags, extract_wikilinks, rename_links
from .planner import next_occurrence

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'todo',
    priority INTEGER NOT NULL DEFAULT 0,
    project TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '',
    due TEXT,
    estimate_min INTEGER NOT NULL DEFAULT 0,
    recurrence TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    completed_at TEXT,
    note_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_tasks_status_due ON tasks(status, due);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '',
    pinned INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_notes_title ON notes(title COLLATE NOCASE);
CREATE TABLE IF NOT EXISTS links (
    src_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    target TEXT NOT NULL,
    PRIMARY KEY (src_id, target)
);
CREATE INDEX IF NOT EXISTS idx_links_target ON links(target);
CREATE TABLE IF NOT EXISTS habits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS habit_log (
    habit_id INTEGER NOT NULL REFERENCES habits(id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    PRIMARY KEY (habit_id, day)
);
CREATE TABLE IF NOT EXISTS focus (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER,
    started_at TEXT NOT NULL,
    minutes INTEGER NOT NULL
);
"""


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _split_tags(value: str) -> list[str]:
    return [t for t in value.split(",") if t]


def _join_tags(tags: Iterable[str]) -> str:
    seen: dict[str, str] = {}
    for t in tags:
        t = t.strip().lstrip("#").replace(",", "")
        if t and t.lower() not in seen:
            seen[t.lower()] = t
    return ",".join(seen.values())


def _task_from_row(r: sqlite3.Row) -> Task:
    return Task(
        id=r["id"], title=r["title"], notes=r["notes"], status=r["status"],
        priority=r["priority"], project=r["project"], tags=_split_tags(r["tags"]),
        due=date.fromisoformat(r["due"]) if r["due"] else None,
        estimate_min=r["estimate_min"], recurrence=r["recurrence"],
        created_at=_dt(r["created_at"]), completed_at=_dt(r["completed_at"]),
        note_id=r["note_id"],
    )


def _note_from_row(r: sqlite3.Row) -> Note:
    return Note(
        id=r["id"], title=r["title"], body=r["body"], tags=_split_tags(r["tags"]),
        pinned=bool(r["pinned"]), created_at=_dt(r["created_at"]), updated_at=_dt(r["updated_at"]),
    )


def _fts_query(text: str) -> str:
    words = re.findall(r"[\w]+", text, flags=re.UNICODE)
    return " ".join(f'"{w}"*' for w in words)


class Storage:
    """Thread-safe (serialized) wrapper around one SQLite connection."""

    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        if self.path != ":memory:":
            self._db.execute("PRAGMA journal_mode = WAL")
        self._db.executescript(SCHEMA)
        self.has_fts = self._init_fts()

    # ---- lifecycle ----------------------------------------------------
    def close(self) -> None:
        with self._lock:
            self._db.commit()
            self._db.close()

    def _init_fts(self) -> bool:
        try:
            self._db.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5("
                "kind UNINDEXED, ref_id UNINDEXED, title, body, tokenize='unicode61')"
            )
            return True
        except sqlite3.OperationalError:
            return False

    def _index(self, kind: str, ref_id: int, title: str, body: str) -> None:
        if not self.has_fts:
            return
        self._db.execute("DELETE FROM search WHERE kind=? AND ref_id=?", (kind, ref_id))
        self._db.execute("INSERT INTO search(kind, ref_id, title, body) VALUES (?,?,?,?)",
                         (kind, ref_id, title, body))

    def _unindex(self, kind: str, ref_id: int) -> None:
        if self.has_fts:
            self._db.execute("DELETE FROM search WHERE kind=? AND ref_id=?", (kind, ref_id))

    # ---- tasks --------------------------------------------------------
    def add_task(self, task: Task) -> Task:
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO tasks(title, notes, status, priority, project, tags, due, estimate_min,"
                " recurrence, created_at, completed_at, note_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (task.title.strip(), task.notes, task.status, task.priority, task.project.strip(),
                 _join_tags(task.tags), task.due.isoformat() if task.due else None,
                 task.estimate_min, task.recurrence, _now().isoformat(),
                 _now().isoformat() if task.status == "done" else None, task.note_id),
            )
            task_id = int(cur.lastrowid)
            self._index("task", task_id, task.title.strip(), f"{task.notes} {task.project} {' '.join(task.tags)}")
            self._db.commit()
            return self.get_task(task_id)  # type: ignore[return-value]

    def get_task(self, task_id: int) -> Task | None:
        with self._lock:
            r = self._db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            return _task_from_row(r) if r else None

    def update_task(self, task: Task) -> Task:
        with self._lock:
            old = self.get_task(task.id)
            completed = old.completed_at if old else None
            if task.status == "done" and not completed:
                completed = _now()
            elif task.status != "done":
                completed = None
            self._db.execute(
                "UPDATE tasks SET title=?, notes=?, status=?, priority=?, project=?, tags=?, due=?,"
                " estimate_min=?, recurrence=?, completed_at=?, note_id=? WHERE id=?",
                (task.title.strip(), task.notes, task.status, task.priority, task.project.strip(),
                 _join_tags(task.tags), task.due.isoformat() if task.due else None,
                 task.estimate_min, task.recurrence, completed.isoformat() if completed else None,
                 task.note_id, task.id),
            )
            self._index("task", task.id, task.title.strip(), f"{task.notes} {task.project} {' '.join(task.tags)}")
            self._db.commit()
            return self.get_task(task.id)  # type: ignore[return-value]

    def set_status(self, task_id: int, status: str, today: date | None = None) -> Task | None:
        """Change status. Completing a recurring task spawns its next occurrence."""
        with self._lock:
            task = self.get_task(task_id)
            if task is None:
                return None
            was_done = task.done
            task.status = status
            updated = self.update_task(task)
            if status == "done" and not was_done and task.recurrence:
                nxt = next_occurrence(task.due, task.recurrence, today or date.today())
                if nxt:
                    clone = Task(title=task.title, notes=task.notes, priority=task.priority,
                                 project=task.project, tags=list(task.tags), due=nxt,
                                 estimate_min=task.estimate_min, recurrence=task.recurrence,
                                 note_id=task.note_id)
                    self.add_task(clone)
            return updated

    def delete_task(self, task_id: int) -> None:
        with self._lock:
            self._db.execute("DELETE FROM tasks WHERE id=?", (task_id,))
            self._unindex("task", task_id)
            self._db.commit()

    def list_tasks(self, *, status: str | None = None, include_done: bool = True,
                   project: str | None = None, tag: str | None = None,
                   due_on_or_before: date | None = None, due_on: date | None = None,
                   due_between: tuple[date, date] | None = None,
                   no_due: bool = False, query: str = "") -> list[Task]:
        sql = ["SELECT * FROM tasks WHERE 1=1"]
        args: list = []
        if status:
            sql.append("AND status=?"); args.append(status)
        if not include_done:
            sql.append("AND status!='done'")
        if project:
            sql.append("AND project=? COLLATE NOCASE"); args.append(project)
        if tag:
            sql.append("AND (',' || tags || ',') LIKE ? ESCAPE '\\'")
            args.append(f"%,{tag.replace('%', '').replace('_', '')},%")
        if due_on_or_before:
            sql.append("AND due IS NOT NULL AND due<=?"); args.append(due_on_or_before.isoformat())
        if due_on:
            sql.append("AND due=?"); args.append(due_on.isoformat())
        if due_between:
            sql.append("AND due>=? AND due<=?"); args.extend(d.isoformat() for d in due_between)
        if no_due:
            sql.append("AND due IS NULL")
        if query.strip():
            sql.append("AND (title LIKE ? OR notes LIKE ? OR project LIKE ? OR tags LIKE ?)")
            args.extend([f"%{query.strip()}%"] * 4)
        sql.append("ORDER BY (status='done'), COALESCE(due,'9999-12-31'), priority DESC, id")
        with self._lock:
            return [_task_from_row(r) for r in self._db.execute(" ".join(sql), args)]

    def completed_on(self, day: date) -> list[Task]:
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM tasks WHERE status='done' AND substr(completed_at,1,10)=? ORDER BY completed_at DESC",
                (day.isoformat(),))
            return [_task_from_row(r) for r in rows]

    def projects(self) -> list[str]:
        with self._lock:
            rows = self._db.execute(
                "SELECT DISTINCT project FROM tasks WHERE project!='' ORDER BY project COLLATE NOCASE")
            return [r[0] for r in rows]

    # ---- notes --------------------------------------------------------
    def _unique_title(self, title: str, exclude_id: int = 0) -> str:
        base = title.strip() or "Untitled"
        candidate, n = base, 2
        while True:
            r = self._db.execute("SELECT id FROM notes WHERE title=? COLLATE NOCASE", (candidate,)).fetchone()
            if r is None or r["id"] == exclude_id:
                return candidate
            candidate = f"{base} ({n})"
            n += 1

    def _write_links(self, note_id: int, body: str) -> None:
        self._db.execute("DELETE FROM links WHERE src_id=?", (note_id,))
        for target in extract_wikilinks(body):
            self._db.execute("INSERT OR IGNORE INTO links(src_id, target) VALUES (?,?)",
                             (note_id, target.lower()))

    def add_note(self, title: str, body: str = "", tags: Iterable[str] = ()) -> Note:
        with self._lock:
            now = _now().isoformat()
            title = self._unique_title(title)
            all_tags = _join_tags([*tags, *extract_tags(body)])
            cur = self._db.execute(
                "INSERT INTO notes(title, body, tags, pinned, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                (title, body, all_tags, 0, now, now))
            nid = int(cur.lastrowid)
            self._write_links(nid, body)
            self._index("note", nid, title, body)
            self._db.commit()
            return self.get_note(nid)  # type: ignore[return-value]

    def get_note(self, note_id: int) -> Note | None:
        with self._lock:
            r = self._db.execute("SELECT * FROM notes WHERE id=?", (note_id,)).fetchone()
            return _note_from_row(r) if r else None

    def note_by_title(self, title: str) -> Note | None:
        with self._lock:
            r = self._db.execute("SELECT * FROM notes WHERE title=? COLLATE NOCASE", (title.strip(),)).fetchone()
            return _note_from_row(r) if r else None

    def update_note(self, note_id: int, *, title: str | None = None, body: str | None = None,
                    tags: Iterable[str] | None = None, pinned: bool | None = None) -> Note:
        with self._lock:
            note = self.get_note(note_id)
            if note is None:
                raise KeyError(note_id)
            old_title = note.title
            new_title = self._unique_title(title, note_id) if title is not None else old_title
            new_body = note.body if body is None else body
            if new_title != old_title:
                self._rename_in_other_notes(note_id, old_title, new_title)
            merged_tags = _join_tags([*(tags or []), *extract_tags(new_body)])
            self._db.execute(
                "UPDATE notes SET title=?, body=?, tags=?, pinned=?, updated_at=? WHERE id=?",
                (new_title, new_body, merged_tags,
                 int(note.pinned if pinned is None else pinned), _now().isoformat(), note_id))
            self._write_links(note_id, new_body)
            self._index("note", note_id, new_title, new_body)
            self._db.commit()
            return self.get_note(note_id)  # type: ignore[return-value]

    def _rename_in_other_notes(self, note_id: int, old: str, new: str) -> None:
        rows = self._db.execute(
            "SELECT n.id, n.title, n.body FROM notes n JOIN links l ON l.src_id=n.id "
            "WHERE l.target=? AND n.id!=?", (old.lower(), note_id)).fetchall()
        for r in rows:
            body = rename_links(r["body"], old, new)
            self._db.execute("UPDATE notes SET body=? WHERE id=?", (body, r["id"]))
            self._write_links(r["id"], body)
            self._index("note", r["id"], r["title"], body)

    def delete_note(self, note_id: int) -> None:
        with self._lock:
            self._db.execute("UPDATE tasks SET note_id=NULL WHERE note_id=?", (note_id,))
            self._db.execute("DELETE FROM notes WHERE id=?", (note_id,))
            self._unindex("note", note_id)
            self._db.commit()

    def list_notes(self, *, query: str = "", tag: str | None = None, limit: int = 1000) -> list[Note]:
        sql = ["SELECT * FROM notes WHERE 1=1"]
        args: list = []
        if tag:
            sql.append("AND (',' || tags || ',') LIKE ? ESCAPE '\\'")
            args.append(f"%,{tag.replace('%', '').replace('_', '')},%")
        if query.strip():
            ids = [h.ref_id for h in self.search(query, kinds=("note",), limit=500)]
            if not ids:
                return []
            sql.append(f"AND id IN ({','.join('?' * len(ids))})")
            args.extend(ids)
        sql.append("ORDER BY pinned DESC, updated_at DESC LIMIT ?")
        args.append(limit)
        with self._lock:
            return [_note_from_row(r) for r in self._db.execute(" ".join(sql), args)]

    def note_tags(self) -> list[tuple[str, int]]:
        counts: dict[str, int] = {}
        with self._lock:
            for r in self._db.execute("SELECT tags FROM notes WHERE tags!=''"):
                for t in _split_tags(r[0]):
                    counts[t] = counts.get(t, 0) + 1
        return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))

    def backlinks(self, note_id: int) -> list[Note]:
        note = self.get_note(note_id)
        if note is None:
            return []
        with self._lock:
            rows = self._db.execute(
                "SELECT n.* FROM notes n JOIN links l ON l.src_id=n.id "
                "WHERE l.target=? AND n.id!=? ORDER BY n.updated_at DESC", (note.title.lower(), note_id))
            return [_note_from_row(r) for r in rows]

    def outgoing(self, note_id: int) -> list[tuple[str, int | None]]:
        """(target title, resolved note id or None) for every link in the note."""
        note = self.get_note(note_id)
        if note is None:
            return []
        out = []
        for target in extract_wikilinks(note.body):
            hit = self.note_by_title(target)
            out.append((target, hit.id if hit else None))
        return out

    def graph(self) -> tuple[list[tuple[int, str]], list[tuple[int, int]]]:
        with self._lock:
            nodes = [(r["id"], r["title"]) for r in self._db.execute("SELECT id, title FROM notes")]
            edges = [(r[0], r[1]) for r in self._db.execute(
                "SELECT l.src_id, n.id FROM links l JOIN notes n ON n.title=l.target COLLATE NOCASE "
                "WHERE l.src_id!=n.id")]
        return nodes, edges

    def daily_note(self, day: date) -> Note:
        title = day.isoformat()
        existing = self.note_by_title(title)
        if existing:
            return existing
        body = f"# {day.strftime('%A, %B %d, %Y')}\n\n#daily\n\n## Focus\n\n- \n\n## Log\n\n"
        return self.add_note(title, body, tags=["daily"])

    # ---- search -------------------------------------------------------
    def search(self, text: str, *, kinds: tuple[str, ...] = ("task", "note"), limit: int = 30) -> list[SearchHit]:
        text = text.strip()
        if not text:
            return []
        with self._lock:
            if self.has_fts:
                q = _fts_query(text)
                if not q:
                    return []
                marks = ",".join("?" * len(kinds))
                rows = self._db.execute(
                    f"SELECT kind, ref_id, title, snippet(search, 3, '', '', ' ... ', 12) AS snip "
                    f"FROM search WHERE search MATCH ? AND kind IN ({marks}) ORDER BY rank LIMIT ?",
                    (q, *kinds, limit)).fetchall()
                return [SearchHit(r["kind"], int(r["ref_id"]), r["title"], r["snip"] or "") for r in rows]
            like = f"%{text}%"
            hits: list[SearchHit] = []
            if "task" in kinds:
                for r in self._db.execute("SELECT id, title, notes FROM tasks WHERE title LIKE ? OR notes LIKE ? LIMIT ?",
                                          (like, like, limit)):
                    hits.append(SearchHit("task", r["id"], r["title"], r["notes"][:80]))
            if "note" in kinds:
                for r in self._db.execute("SELECT id, title, body FROM notes WHERE title LIKE ? OR body LIKE ? LIMIT ?",
                                          (like, like, limit)):
                    hits.append(SearchHit("note", r["id"], r["title"], r["body"][:80]))
            return hits[:limit]

    # ---- focus and statistics ------------------------------------------
    def log_focus(self, minutes: int, task_id: int | None = None, when: datetime | None = None) -> None:
        with self._lock:
            self._db.execute("INSERT INTO focus(task_id, started_at, minutes) VALUES (?,?,?)",
                             (task_id, (when or _now()).replace(microsecond=0).isoformat(), minutes))
            self._db.commit()

    def backdate_completion(self, task_id: int, when: datetime) -> None:
        """Used by demo seeding to build a believable history."""
        with self._lock:
            self._db.execute("UPDATE tasks SET status='done', completed_at=? WHERE id=?",
                             (when.replace(microsecond=0).isoformat(), task_id))
            self._db.commit()

    def focus_minutes_by_day(self, days: int, today: date) -> list[int]:
        start = today - timedelta(days=days - 1)
        buckets = {start + timedelta(days=i): 0 for i in range(days)}
        with self._lock:
            for r in self._db.execute("SELECT started_at, minutes FROM focus WHERE started_at>=?",
                                      (start.isoformat(),)):
                d = datetime.fromisoformat(r["started_at"]).date()
                if d in buckets:
                    buckets[d] += r["minutes"]
        return list(buckets.values())

    def completed_by_day(self, days: int, today: date) -> list[int]:
        start = today - timedelta(days=days - 1)
        buckets = {start + timedelta(days=i): 0 for i in range(days)}
        with self._lock:
            for r in self._db.execute(
                    "SELECT completed_at FROM tasks WHERE status='done' AND completed_at>=?", (start.isoformat(),)):
                d = datetime.fromisoformat(r[0]).date()
                if d in buckets:
                    buckets[d] += 1
        return list(buckets.values())

    def streak(self, today: date) -> int:
        """Consecutive days (ending today or yesterday) with at least one completed task."""
        with self._lock:
            days = {datetime.fromisoformat(r[0]).date() for r in self._db.execute(
                "SELECT completed_at FROM tasks WHERE status='done' AND completed_at IS NOT NULL")}
        cursor = today if today in days else today - timedelta(days=1)
        count = 0
        while cursor in days:
            count += 1
            cursor -= timedelta(days=1)
        return count

    # ---- habits ----------------------------------------------------------
    def add_habit(self, name: str) -> int:
        with self._lock:
            cur = self._db.execute("INSERT INTO habits(name, created_at) VALUES (?,?)",
                                   (name.strip(), _now().isoformat()))
            self._db.commit()
            return int(cur.lastrowid)

    def list_habits(self) -> list[dict]:
        with self._lock:
            return [{"id": r["id"], "name": r["name"]} for r in
                    self._db.execute("SELECT id, name FROM habits ORDER BY id")]

    def rename_habit(self, habit_id: int, name: str) -> None:
        with self._lock:
            self._db.execute("UPDATE habits SET name=? WHERE id=?", (name.strip(), habit_id))
            self._db.commit()

    def delete_habit(self, habit_id: int) -> None:
        with self._lock:
            self._db.execute("DELETE FROM habits WHERE id=?", (habit_id,))
            self._db.commit()

    def toggle_habit(self, habit_id: int, day: date) -> bool:
        """Flip one day. Returns True when the day is now marked done."""
        with self._lock:
            iso = day.isoformat()
            hit = self._db.execute("SELECT 1 FROM habit_log WHERE habit_id=? AND day=?", (habit_id, iso)).fetchone()
            if hit:
                self._db.execute("DELETE FROM habit_log WHERE habit_id=? AND day=?", (habit_id, iso))
            else:
                self._db.execute("INSERT INTO habit_log(habit_id, day) VALUES (?,?)", (habit_id, iso))
            self._db.commit()
            return not hit

    def habit_days(self, habit_id: int) -> set[date]:
        with self._lock:
            return {date.fromisoformat(r[0]) for r in
                    self._db.execute("SELECT day FROM habit_log WHERE habit_id=?", (habit_id,))}

    # ---- period queries for insights -----------------------------------------
    def completed_between(self, start: date, end: date) -> list[Task]:
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM tasks WHERE status='done' AND substr(completed_at,1,10)>=? AND substr(completed_at,1,10)<=? "
                "ORDER BY completed_at", (start.isoformat(), end.isoformat()))
            return [_task_from_row(r) for r in rows]

    def notes_updated_between(self, start: date, end: date) -> list[Note]:
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM notes WHERE substr(updated_at,1,10)>=? AND substr(updated_at,1,10)<=? "
                "ORDER BY updated_at DESC", (start.isoformat(), end.isoformat()))
            return [_note_from_row(r) for r in rows]

    def focus_by_project(self, start: date, end: date) -> dict[str, int]:
        with self._lock:
            rows = self._db.execute(
                "SELECT COALESCE(NULLIF(t.project,''), '(no project)') AS p, SUM(f.minutes) AS m "
                "FROM focus f LEFT JOIN tasks t ON t.id=f.task_id "
                "WHERE substr(f.started_at,1,10)>=? AND substr(f.started_at,1,10)<=? GROUP BY p",
                (start.isoformat(), end.isoformat()))
            return {r["p"]: int(r["m"]) for r in rows}

    def completed_by_project(self, start: date, end: date) -> dict[str, int]:
        with self._lock:
            rows = self._db.execute(
                "SELECT COALESCE(NULLIF(project,''), '(no project)') AS p, COUNT(*) AS c FROM tasks "
                "WHERE status='done' AND substr(completed_at,1,10)>=? AND substr(completed_at,1,10)<=? GROUP BY p",
                (start.isoformat(), end.isoformat()))
            return {r["p"]: int(r["c"]) for r in rows}

    def stats(self, today: date) -> dict[str, int]:
        iso = today.isoformat()
        with self._lock:
            q = lambda sql, *a: int(self._db.execute(sql, a).fetchone()[0])  # noqa: E731
            return {
                "open": q("SELECT COUNT(*) FROM tasks WHERE status!='done'"),
                "overdue": q("SELECT COUNT(*) FROM tasks WHERE status!='done' AND due IS NOT NULL AND due<?", iso),
                "due_today": q("SELECT COUNT(*) FROM tasks WHERE status!='done' AND due=?", iso),
                "done_today": q("SELECT COUNT(*) FROM tasks WHERE status='done' AND substr(completed_at,1,10)=?", iso),
                "notes": q("SELECT COUNT(*) FROM notes"),
                "links": q("SELECT COUNT(*) FROM links"),
                "focus_today": q("SELECT COALESCE(SUM(minutes),0) FROM focus WHERE substr(started_at,1,10)=?", iso),
                "streak": self.streak(today),
            }


# ---- standalone helpers (own connections, safe to run in worker threads) ----
def _safe_filename(title: str) -> str:
    name = re.sub(r'[\\/:*?"<>|]+', "-", title).strip(" .") or "untitled"
    return name[:120]


def export_markdown(db_path: str, out_dir: str) -> int:
    """Write every note as a .md file with simple front matter. Returns the note count."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        used: set[str] = set()
        count = 0
        for r in conn.execute("SELECT * FROM notes ORDER BY id"):
            stem = _safe_filename(r["title"])
            unique, n = stem, 2
            while unique.lower() in used:
                unique = f"{stem}-{n}"
                n += 1
            used.add(unique.lower())
            front = ["---", f"title: {r['title']}", f"created: {r['created_at']}",
                     f"updated: {r['updated_at']}"]
            if r["tags"]:
                front.append(f"tags: [{', '.join(_split_tags(r['tags']))}]")
            front.append("---\n")
            (out / f"{unique}.md").write_text("\n".join(front) + r["body"], encoding="utf-8")
            count += 1
        return count
    finally:
        conn.close()


def backup_database(db_path: str, dest: str) -> None:
    """Consistent online copy using SQLite's backup API."""
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(db_path)
    dst = sqlite3.connect(dest)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
