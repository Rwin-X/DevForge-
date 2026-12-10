"""Application model: the only place where core objects meet Qt signals."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from ..core.activity import Activity, Event
from ..core.auth import hash_pin
from ..core.netinfo import build_url, local_ips
from ..core.server import HubConfig, HubServer
from ..core.storage import FileEntry, FileStore
from . import theme
from .settings import Settings
from .workers import run_task

DEFAULT_PORT = 8765
WEB_THEME = {
    "bg": theme.BG_BASE, "elev": theme.BG_ELEVATED, "hover": theme.BG_HOVER,
    "sunk": theme.BG_SUNKEN, "border": theme.BORDER, "text": theme.TEXT_PRIMARY,
    "text2": theme.TEXT_SECONDARY, "text3": theme.TEXT_TERTIARY,
    "accent": theme.ACCENT, "danger": theme.DANGER,
}


class AppModel(QObject):
    running_changed = pyqtSignal(bool)
    activity_event = pyqtSignal(object)        # core.activity.Event, emitted from server threads
    files_loaded = pyqtSignal(object)          # list[FileEntry]
    config_changed = pyqtSignal()
    job_progress = pyqtSignal(float, str)
    job_finished = pyqtSignal(str)             # summary text
    message = pyqtSignal(str, str)             # text, kind ("info" | "error")

    def __init__(self, settings: Settings, parent: QObject | None = None):
        super().__init__(parent)
        self.settings = settings
        folder = settings.get("folder", str(Path.home() / "HubShare"), str)
        self.store = FileStore(folder)
        self.activity = Activity()
        self.server = HubServer(self.store, self.activity, self._load_config())
        self.files: list[FileEntry] = []
        self._ips: list[str] = []
        self._ip_index = 0
        self._refreshing = False
        self._refresh_again = False
        self._job = None

        self._unsubscribe = self.activity.subscribe(self.activity_event.emit)
        self.activity_event.connect(self._on_event)

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(250)
        self._debounce.timeout.connect(self.refresh_files)
        self._poll = QTimer(self)
        self._poll.setInterval(5000)
        self._poll.timeout.connect(self.refresh_files)
        self._poll.start()
        self.refresh_addresses()

    # ------------------------------------------------------------ config
    def _load_config(self) -> HubConfig:
        s = self.settings
        return HubConfig(
            port=s.get("port", DEFAULT_PORT, int),
            title="Hub",
            allow_upload=s.get("allow_upload", True, bool),
            allow_download=s.get("allow_download", True, bool),
            allow_delete=s.get("allow_delete", False, bool),
            pin_hash=s.get("pin_hash", "", str),
            max_upload_mb=s.get("max_upload_mb", 0, int),
            theme=WEB_THEME,
        )

    @property
    def config(self) -> HubConfig:
        return self.server.config

    @property
    def running(self) -> bool:
        return self.server.running

    def set_option(self, key: str, value) -> None:
        """Persist one option and apply it to the live server."""
        if key == "port":
            self._set_port(int(value))
            return
        self.settings.set(key, value)
        self.server.configure(replace(self.config, **{key: value}))
        self.config_changed.emit()

    def _set_port(self, port: int) -> None:
        if port == self.config.port:
            return
        was_running = self.running
        if was_running:
            self.server.stop()
        previous = self.config
        self.server.configure(replace(previous, port=port))
        if was_running:
            try:
                self.server.start()
            except OSError:
                self.server.configure(previous)
                try:
                    self.server.start()
                except OSError:
                    pass
                self.message.emit(f"Port {port} is not available", "error")
                self.running_changed.emit(self.running)
                self.config_changed.emit()
                return
        self.settings.set("port", port)
        self.running_changed.emit(self.running)
        self.config_changed.emit()

    def set_pin(self, pin: str) -> None:
        """Hash on a worker thread (scrypt is deliberately slow) and apply."""
        def job(ctx):
            return hash_pin(pin) if pin else ""

        def done(pin_hash: str) -> None:
            self.settings.set("pin_hash", pin_hash)
            self.server.configure(replace(self.config, pin_hash=pin_hash))
            self.config_changed.emit()
            self.message.emit("PIN updated" if pin_hash else "PIN removed", "info")

        run_task(job, on_result=done, on_error=self._fail, owner=self)

    def set_folder(self, path: str) -> None:
        try:
            self.store.set_root(path)
        except OSError as exc:
            self.message.emit(f"Cannot use that folder: {exc}", "error")
            return
        self.settings.set("folder", str(self.store.root))
        self.config_changed.emit()
        self.refresh_files()

    # ------------------------------------------------------------ server
    def start(self) -> None:
        if self.running:
            return
        try:
            self.server.start()
        except OSError:
            self.message.emit(f"Port {self.config.port} is already in use", "error")
        self.running_changed.emit(self.running)

    def stop(self) -> None:
        if self.running:
            self.server.stop()
            self.running_changed.emit(False)

    def toggle(self) -> None:
        self.stop() if self.running else self.start()

    def shutdown(self) -> None:
        self._unsubscribe()
        self.server.stop()

    # ------------------------------------------------------------ addresses
    def refresh_addresses(self) -> None:
        self._ips = local_ips() or ["127.0.0.1"]
        self._ip_index = min(self._ip_index, len(self._ips) - 1)

    @property
    def address_count(self) -> int:
        return len(self._ips)

    @property
    def address_position(self) -> int:
        return self._ip_index

    def next_address(self) -> None:
        self._ip_index = (self._ip_index + 1) % len(self._ips)
        self.config_changed.emit()

    @property
    def url(self) -> str:
        return build_url(self._ips[self._ip_index], self.config.port)

    def url_for(self, name: str) -> str:
        from urllib.parse import quote
        return f"{self.url}/files/{quote(name, safe='')}"

    # ------------------------------------------------------------ files
    def refresh_files(self) -> None:
        if self._refreshing:
            self._refresh_again = True
            return
        self._refreshing = True

        def done() -> None:
            self._refreshing = False
            if self._refresh_again:
                self._refresh_again = False
                self.refresh_files()

        run_task(lambda ctx: self.store.list(), on_result=self._loaded,
                 on_error=self._fail, on_done=done, owner=self)

    def _loaded(self, files: list[FileEntry]) -> None:
        self.files = files
        self.files_loaded.emit(files)

    def import_paths(self, paths: list[str]) -> None:
        if self._job is not None:
            self.message.emit("Another transfer is still running", "error")
            return
        store = self.store

        def job(ctx):
            sources = [Path(p) for p in paths if Path(p).is_file()]
            skipped = len(paths) - len(sources)
            total = sum(p.stat().st_size for p in sources) or 1
            state = {"done": 0, "last": 0.0}

            def on_chunk(n: int) -> None:
                state["done"] += n
                frac = state["done"] / total
                if frac - state["last"] >= 0.005 or frac >= 1.0:
                    state["last"] = frac
                    ctx.progress(frac, current)

            ok = 0
            current = ""
            for src in sources:
                ctx.check()
                current = src.name
                store.import_file(src, on_chunk=on_chunk, check=ctx.check)
                ok += 1
            return ok, skipped

        def result(value) -> None:
            ok, skipped = value
            text = f"Added {ok} file{'s' if ok != 1 else ''}"
            if skipped:
                text += f", skipped {skipped} folder{'s' if skipped != 1 else ''}"
            self.job_finished.emit(text)
            self.refresh_files()

        self._start_job(job, result)

    def export_file(self, name: str, dest: str) -> None:
        if self._job is not None:
            self.message.emit("Another transfer is still running", "error")
            return
        store = self.store

        def job(ctx):
            size = store.path_for(name).stat().st_size or 1
            state = {"done": 0}

            def on_chunk(n: int) -> None:
                state["done"] += n
                ctx.progress(min(1.0, state["done"] / size), name)

            store.export_file(name, dest, on_chunk=on_chunk, check=ctx.check)
            return name

        self._start_job(job, lambda n: self.job_finished.emit(f"Saved {n}"))

    def delete_files(self, names: list[str]) -> None:
        store = self.store

        def job(ctx):
            removed = 0
            for name in names:
                ctx.check()
                try:
                    store.delete(name)
                    removed += 1
                except Exception:
                    pass
            return removed

        def result(count: int) -> None:
            self.message.emit(f"Deleted {count} file{'s' if count != 1 else ''}", "info")
            self.refresh_files()

        run_task(job, on_result=result, on_error=self._fail, owner=self)

    def _start_job(self, job, on_result) -> None:
        self._job = run_task(job, on_result=on_result, on_error=self._fail,
                             on_progress=self._relay_progress, on_done=self._job_done, owner=self)
        self.job_progress.emit(0.0, "")

    def _relay_progress(self, fraction: float, text: str) -> None:
        self.job_progress.emit(fraction, text)

    def _job_done(self) -> None:
        self._job = None
        self.job_progress.emit(-1.0, "")           # -1 hides the progress bar

    def cancel_job(self) -> None:
        if self._job is not None:
            self._job.cancel()

    @property
    def busy(self) -> bool:
        return self._job is not None

    # ------------------------------------------------------------ events
    def _on_event(self, event: Event) -> None:
        if event.kind in ("upload", "delete"):
            self._debounce.start()

    def _fail(self, text: str) -> None:
        self.message.emit(text, "error")
