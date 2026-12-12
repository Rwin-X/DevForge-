"""Monitoring state and scheduling, independent of any window."""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QFileSystemWatcher, QObject, QTimer, pyqtSignal

from ..core import fim
from .workers import run_task


class Monitor(QObject):
    changed = pyqtSignal()
    alerts = pyqtSignal(list)
    failed = pyqtSignal(str)

    def __init__(self, data_dir: Path | None = None):
        super().__init__()
        self.data_dir = data_dir or Path.home() / ".filesentry"
        self.targets: list[str] = []
        self.interval, self.theme = 5, "light"
        self.baseline: dict | None = None
        self.baseline_id = "none"
        self.events: list[dict] = []
        self.active: dict[str, fim.Change] = {}
        self.running = self.busy = False
        self.last_scan = "never"
        self._generation = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.scan)
        self._debounce = QTimer(self, singleShot=True, interval=400)
        self._debounce.timeout.connect(self.scan)
        self._watcher = QFileSystemWatcher(self)
        self._watcher.fileChanged.connect(self._poke)
        self._watcher.directoryChanged.connect(self._poke)
        self._load()

    def _load(self):
        try:
            config = self.data_dir / "config.json"
            if config.exists():
                data = json.loads(config.read_text(encoding="utf-8"))
                self.targets, self.interval, self.theme = data["targets"], data["interval"], data["theme"]
            path = self.data_dir / "baseline.json"
            if path.exists():
                targets, entries = fim.load_baseline(path)
                if targets == self.targets:
                    self.baseline = entries
                    self.baseline_id = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            QTimer.singleShot(0, lambda message=f"Saved state is damaged: {exc}", s=self.failed: s.emit(message))

    def save_config(self):
        fim.write_json(self.data_dir / "config.json",
                       {"targets": self.targets, "interval": self.interval, "theme": self.theme})

    def set_targets(self, targets: list[str]):
        self.stop()
        self.targets = targets
        self.baseline, self.baseline_id, self.active = None, "none", {}
        self._generation += 1
        self.save_config()
        self.changed.emit()

    def set_interval(self, seconds: int):
        self.interval = seconds
        self._timer.setInterval(seconds * 1000)
        self.save_config()

    def start(self):
        if self.baseline is None:
            self.failed.emit("Build a baseline first")
            return
        self.running = True
        self._timer.start(self.interval * 1000)
        self.scan()
        self.changed.emit()

    def stop(self):
        self.running = False
        self._timer.stop()
        self._debounce.stop()
        watched = self._watcher.files() + self._watcher.directories()
        if watched:
            self._watcher.removePaths(watched)
        self.changed.emit()

    def build_baseline(self):
        if not self.targets:
            self.failed.emit("Add at least one file or folder")
            return
        self.stop()
        self._run(self._store_baseline)

    def scan(self):
        if self.running and not self.busy:
            self._run(self._apply)

    def _poke(self, _path: str):
        if self.running:
            self._debounce.start()

    def _run(self, handler):
        if self.busy:
            self.failed.emit("A scan is still running")
            return
        self.busy = True
        generation, targets, exclude = self._generation, list(self.targets), str(self.data_dir)

        def job(ctx):
            return generation, handler.__name__, fim.scan(targets, exclude, ctx.check)

        run_task(job, on_result=self._finished, on_error=self._error, owner=self)
        self.changed.emit()

    def _error(self, error):
        self.busy = False
        self.failed.emit(f"Scan failed: {error}")
        self.changed.emit()

    def _finished(self, result):
        generation, handler, (entries, errors) = result
        self.busy = False
        if generation == self._generation:
            try:
                getattr(self, handler)(entries, errors)
            except OSError as exc:
                self.failed.emit(f"Cannot write data: {exc}")
        self.changed.emit()

    def _store_baseline(self, entries, errors):
        path = self.data_dir / "baseline.json"
        fim.save_baseline(path, self.targets, entries)
        self.baseline, self.active = entries, {}
        self.baseline_id = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        self.last_scan = datetime.now().strftime("%H:%M:%S")
        if errors:
            self.failed.emit(f"{len(errors)} path(s) unreadable and not in the baseline")

    def _apply(self, entries, errors):
        if not self.running:
            return
        current = {c.path: c for c in fim.compare(self.baseline, entries, errors)}
        fresh = [c for p, c in current.items() if self.active.get(p) != c]
        fresh += [fim.Change("restored", p, "info", "Matches baseline again", "")
                  for p in self.active.keys() - current.keys()]
        self.active = current
        self.last_scan = datetime.now().strftime("%H:%M:%S")
        self._watch(entries)
        if fresh:
            stamp = datetime.now().isoformat(sep=" ", timespec="seconds")
            records = [{"time": stamp, **asdict(c)} for c in fresh]
            self.events = (records[::-1] + self.events)[:500]
            self.alerts.emit(records)
            self.data_dir.mkdir(parents=True, exist_ok=True)
            with open(self.data_dir / "events.jsonl", "a", encoding="utf-8") as log:
                log.writelines(json.dumps(r) + "\n" for r in records)

    def _watch(self, entries):
        """Atomic saves drop file watches, so they are re-added after every scan."""
        wanted = set(entries) | {os.path.dirname(p) for p in entries}
        wanted -= set(self._watcher.files()) | set(self._watcher.directories())
        room = 2000 - len(self._watcher.files()) - len(self._watcher.directories())
        paths = [p for p in wanted if os.path.exists(p)][:max(room, 0)]
        if paths:
            self._watcher.addPaths(paths)
