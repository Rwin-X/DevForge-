"""Play queue: an ordered list of tracks and a current position."""
from __future__ import annotations

from pathlib import Path


class PlayQueue:
    def __init__(self, tracks: list[Path] | None = None) -> None:
        self._tracks: list[Path] = list(tracks or [])
        self._index: int = -1

    def __len__(self) -> int:
        return len(self._tracks)

    @property
    def tracks(self) -> list[Path]:
        return list(self._tracks)

    @property
    def index(self) -> int:
        return self._index

    @property
    def current(self) -> Path | None:
        if 0 <= self._index < len(self._tracks):
            return self._tracks[self._index]
        return None

    def set_tracks(self, tracks: list[Path], start: int = 0) -> None:
        self._tracks = list(tracks)
        self._index = start if 0 <= start < len(self._tracks) else -1

    def select(self, index: int) -> Path | None:
        if 0 <= index < len(self._tracks):
            self._index = index
            return self._tracks[index]
        return None

    def next(self) -> Path | None:
        """Advance. Returns None (and keeps the position) at the end."""
        if self._index + 1 < len(self._tracks):
            self._index += 1
            return self._tracks[self._index]
        return None

    def previous(self) -> Path | None:
        """Step back. Returns None (and keeps the position) at the start."""
        if self._index > 0:
            self._index -= 1
            return self._tracks[self._index]
        return None
