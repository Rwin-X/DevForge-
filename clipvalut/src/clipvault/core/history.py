"""Pure-Python clipboard history model and on-disk persistence.

No Qt imports here. Qt's clipboard signal just calls into this module
with the new text; everything about ordering, dedup, pinning and
storage format lives here so it can be unit tested headlessly.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path


MAX_UNPINNED_DEFAULT = 200
MAX_ENTRY_CHARS = 200_000  # guard against pasting huge binary-as-text blobs


@dataclass
class ClipEntry:
    id: str
    text: str
    created_at: float
    pinned: bool = False
    pinned_at: float | None = None
    label: str = ""  # optional user-given name for a pinned snippet

    def preview(self, max_len: int = 160) -> str:
        collapsed = " ".join(self.text.split())
        if len(collapsed) <= max_len:
            return collapsed
        return collapsed[: max_len - 1] + "\u2026"

    def line_count(self) -> int:
        return self.text.count("\n") + 1

    def char_count(self) -> int:
        return len(self.text)

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(data: dict) -> "ClipEntry":
        return ClipEntry(
            id=data["id"],
            text=data["text"],
            created_at=data["created_at"],
            pinned=data.get("pinned", False),
            pinned_at=data.get("pinned_at"),
            label=data.get("label", ""),
        )


def new_entry(text: str) -> ClipEntry:
    return ClipEntry(id=uuid.uuid4().hex, text=text, created_at=time.time())


class ClipHistory:
    """In-memory ordered history, newest first. Pinned entries are kept
    indefinitely; unpinned entries beyond max_unpinned are dropped from
    the tail (oldest first)."""

    def __init__(self, max_unpinned: int = MAX_UNPINNED_DEFAULT) -> None:
        self.max_unpinned = max_unpinned
        self._entries: list[ClipEntry] = []

    def __len__(self) -> int:
        return len(self._entries)

    def all(self) -> list[ClipEntry]:
        return list(self._entries)

    def pinned(self) -> list[ClipEntry]:
        return [e for e in self._entries if e.pinned]

    def unpinned(self) -> list[ClipEntry]:
        return [e for e in self._entries if not e.pinned]

    def find(self, entry_id: str) -> ClipEntry | None:
        for e in self._entries:
            if e.id == entry_id:
                return e
        return None

    def add(self, text: str) -> ClipEntry | None:
        """Add new clipboard text to the top of history. Returns the new
        entry, or None if the text was rejected (empty, too large, or a
        duplicate of the current top entry)."""
        if not text or not text.strip():
            return None
        if len(text) > MAX_ENTRY_CHARS:
            text = text[:MAX_ENTRY_CHARS]

        # Dedup against the most recent entry only: re-copying the same
        # thing shouldn't spam history, but the same text copied again
        # later (after other copies happened) is a meaningful re-use.
        if self._entries and self._entries[0].text == text:
            return None

        entry = new_entry(text)
        self._entries.insert(0, entry)
        self._enforce_limit()
        return entry

    def remove(self, entry_id: str) -> bool:
        before = len(self._entries)
        self._entries = [e for e in self._entries if e.id != entry_id]
        return len(self._entries) != before

    def toggle_pin(self, entry_id: str) -> ClipEntry | None:
        entry = self.find(entry_id)
        if entry is None:
            return None
        entry.pinned = not entry.pinned
        entry.pinned_at = time.time() if entry.pinned else None
        self._enforce_limit()
        return entry

    def set_label(self, entry_id: str, label: str) -> ClipEntry | None:
        entry = self.find(entry_id)
        if entry is None:
            return None
        entry.label = label.strip()
        return entry

    def clear_unpinned(self) -> int:
        before = len(self._entries)
        self._entries = [e for e in self._entries if e.pinned]
        return before - len(self._entries)

    def clear_all(self) -> int:
        count = len(self._entries)
        self._entries = []
        return count

    def search(self, query: str) -> list[ClipEntry]:
        query = query.strip().lower()
        if not query:
            return self.all()
        return [
            e for e in self._entries
            if query in e.text.lower() or query in e.label.lower()
        ]

    def _enforce_limit(self) -> None:
        unpinned = [e for e in self._entries if not e.pinned]
        if len(unpinned) <= self.max_unpinned:
            return
        drop_ids = {e.id for e in unpinned[self.max_unpinned:]}
        self._entries = [e for e in self._entries if e.id not in drop_ids]

    # -- persistence ---------------------------------------------------

    def to_json(self) -> str:
        return json.dumps(
            {"version": 1, "entries": [e.to_dict() for e in self._entries]},
            ensure_ascii=False,
        )

    @staticmethod
    def from_json(data: str, max_unpinned: int = MAX_UNPINNED_DEFAULT) -> "ClipHistory":
        history = ClipHistory(max_unpinned=max_unpinned)
        try:
            parsed = json.loads(data)
            raw_entries = parsed.get("entries", [])
        except (json.JSONDecodeError, AttributeError):
            return history
        entries = []
        for raw in raw_entries:
            try:
                entries.append(ClipEntry.from_dict(raw))
            except (KeyError, TypeError):
                continue
        entries.sort(key=lambda e: e.created_at, reverse=True)
        history._entries = entries
        history._enforce_limit()
        return history

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(self.to_json(), encoding="utf-8")
        tmp.replace(path)

    @staticmethod
    def load(path: Path, max_unpinned: int = MAX_UNPINNED_DEFAULT) -> "ClipHistory":
        if not path.exists():
            return ClipHistory(max_unpinned=max_unpinned)
        try:
            data = path.read_text(encoding="utf-8")
        except OSError:
            return ClipHistory(max_unpinned=max_unpinned)
        return ClipHistory.from_json(data, max_unpinned=max_unpinned)
