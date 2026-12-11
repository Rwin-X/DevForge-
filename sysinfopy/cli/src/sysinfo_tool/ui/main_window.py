"""Main window: navigation, background collection, live sampling, export."""

from __future__ import annotations

from datetime import datetime
from functools import partial
from pathlib import Path

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import QApplication, QFileDialog, QHBoxLayout, QLabel, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from ..core.collect import SECTIONS, collect_section
from ..core.live import LiveSampler, Sample
from ..core.processes import snapshot_connections, snapshot_processes
from ..core.report import Report, Section
from ..core.summary import build_summary
from . import app_icons  # noqa: F401  (registers the application icons)
from .frameless import FramelessWindow
from .screens import describe_screens
from .settings import Settings
from .views import CpuView, OverviewView, SectionView, connection_view, process_view
from .widgets import ProgressLine, SidebarNav, Toast
from .workers import run_task

TITLE = "System Information"
NAV = [
    ("overview", "overview", "Overview"), ("system", "info", "System"), ("cpu", "cpu", "CPU"),
    ("memory", "memory", "Memory"), ("storage", "disk", "Storage"), ("graphics", "display", "Graphics"),
    ("network", "network", "Network"), ("battery", "battery", "Battery"), ("sensors", "thermometer", "Sensors"),
    ("processes", "tasks", "Processes"), ("connections", "arrows", "Connections"),
]
# Seconds between automatic refreshes while a page is visible.
AUTO_REFRESH = {"battery": 5, "sensors": 3, "processes": 2, "connections": 3, "network": 5, "memory": 5}


def collect_job(key: str, context: dict, _ctx) -> Section:
    return collect_section(key, context)


def sample_job(sampler: LiveSampler, _ctx) -> Sample:
    return sampler.sample()


def processes_job(_ctx) -> list[dict]:
    return snapshot_processes()


def connections_job(_ctx):
    return snapshot_connections()


class MainWindow(FramelessWindow):
    def __init__(self) -> None:
        super().__init__(TITLE)
        self.settings = Settings("sysinfo-tool", org="devforge")
        self._sampler = LiveSampler()
        self._sections: dict[str, Section] = {}
        self._views: dict[str, QWidget] = {}
        self._busy: set[str] = set()
        self._pending = 0
        self._tick_count = 0

        self.nav = SidebarNav(width=190)
        for key, icon, text in NAV:
            self.nav.add_item(key, icon, text)
        self.nav.changed.connect(self._show_page)

        self.refresh_button = QPushButton("Refresh all")
        self.refresh_button.clicked.connect(self.reload_all)
        self.shot_button = QPushButton("Screenshot")
        self.shot_button.setToolTip("Save the current page as a PNG image (F12)")
        self.shot_button.clicked.connect(self.save_screenshot)
        self.export_button = QPushButton("Export report")
        self.export_button.setObjectName("primary")
        self.export_button.clicked.connect(self.export_report)
        self.status = QLabel("Collecting...")
        self.status.setObjectName("tertiary")

        left = QWidget()
        left.setFixedWidth(190)
        left_col = QVBoxLayout(left)
        left_col.setContentsMargins(0, 0, 0, 12)
        left_col.setSpacing(8)
        left_col.addWidget(self.nav, 1)
        buttons = QVBoxLayout()
        buttons.setContentsMargins(12, 0, 12, 0)
        buttons.setSpacing(8)
        buttons.addWidget(self.refresh_button)
        buttons.addWidget(self.shot_button)
        buttons.addWidget(self.export_button)
        buttons.addWidget(self.status)
        left_col.addLayout(buttons)

        self.stack = QStackedWidget()
        self.overview = OverviewView()
        self._add_view("overview", self.overview)
        for key, title, _ in [(k, t, f) for k, t, f in SECTIONS]:
            view = CpuView() if key == "cpu" else SectionView(key, title)
            view.copy_requested.connect(self._copy_text)
            self._add_view(key, view)
        self.cpu_view = self._views["cpu"]
        self.processes = process_view()
        self.connections = connection_view()
        self._add_view("processes", self.processes)
        self._add_view("connections", self.connections)

        self.progress = ProgressLine()
        right = QWidget()
        right_col = QVBoxLayout(right)
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(0)
        right_col.addWidget(self.progress)
        right_col.addWidget(self.stack, 1)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(left)
        row.addWidget(right, 1)
        holder = QWidget()
        holder.setLayout(row)
        self.set_content(holder)

        self.setMinimumSize(1000, 660)
        if not self.settings.restore_geometry(self):
            self.resize(1180, 760)

        self._shot_shortcut = QShortcut(QKeySequence("F12"), self)
        self._shot_shortcut.activated.connect(self.save_screenshot)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self.reload_all()
        last = self.settings.get("ui/page", "overview")
        self.nav.set_current(last if last in self._views else "overview")

    # ------------------------------------------------------------ pages
    def _add_view(self, key: str, view: QWidget) -> None:
        self._views[key] = view
        self.stack.addWidget(view)

    def _show_page(self, key: str) -> None:
        self.stack.setCurrentWidget(self._views[key])
        self.settings.set("ui/page", key)
        if key == "processes":
            self._refresh_processes()
        elif key == "connections":
            self._refresh_connections()

    # ------------------------------------------------------------ collection
    def reload_all(self) -> None:
        if self._pending:
            return
        context = {"screens": describe_screens()}
        self._pending = len(SECTIONS)
        self.progress.set_indeterminate(True)
        self.refresh_button.setEnabled(False)
        self.status.setText("Collecting...")
        for key, _title, _func in SECTIONS:
            self._start_section(key, context, counted=True)

    def _start_section(self, key: str, context: dict | None = None, counted: bool = False) -> None:
        if key in self._busy:
            if counted:
                self._finish_one()
            return
        self._busy.add(key)
        ctx = context if context is not None else {"screens": describe_screens()}
        run_task(
            partial(collect_job, key, ctx),
            on_result=self._on_section,
            on_error=self._on_error,
            on_done=partial(self._section_done, key, counted),
            owner=self,
        )

    def _on_section(self, section: Section) -> None:
        self._sections[section.key] = section
        view = self._views[section.key]
        view.set_section(section)
        self.overview.set_summary(build_summary(self._sections))

    def _section_done(self, key: str, counted: bool) -> None:
        self._busy.discard(key)
        if counted:
            self._finish_one()

    def _finish_one(self) -> None:
        self._pending = max(0, self._pending - 1)
        if self._pending == 0:
            self.progress.set_indeterminate(False)
            self.refresh_button.setEnabled(True)
            self.status.setText(f"Updated {datetime.now().strftime('%H:%M:%S')}")

    def _on_error(self, message: str) -> None:
        Toast.show_message(self, message, kind="error", ms=4000)

    # ------------------------------------------------------------ live data
    def _tick(self) -> None:
        self._tick_count += 1
        if "live" not in self._busy:
            self._busy.add("live")
            run_task(partial(sample_job, self._sampler), on_result=self._on_sample, on_error=self._on_error,
                     on_done=partial(self._busy.discard, "live"), owner=self)
        current = self.nav.current()
        every = AUTO_REFRESH.get(current or "")
        if every and self._tick_count % every == 0 and not self._pending:
            if current == "processes":
                self._refresh_processes()
            elif current == "connections":
                self._refresh_connections()
            else:
                self._start_section(current)

    def _on_sample(self, sample: Sample) -> None:
        self.overview.update_sample(sample)
        self.cpu_view.update_sample(sample)

    def _refresh_processes(self) -> None:
        if "processes" in self._busy:
            return
        self._busy.add("processes")
        run_task(processes_job, on_result=self.processes.set_rows, on_error=self._on_error,
                 on_done=partial(self._busy.discard, "processes"), owner=self)

    def _refresh_connections(self) -> None:
        if "connections" in self._busy:
            return
        self._busy.add("connections")
        run_task(connections_job, on_result=self._on_connections, on_error=self._on_error,
                 on_done=partial(self._busy.discard, "connections"), owner=self)

    def _on_connections(self, result) -> None:
        rows, warning = result
        self.connections.set_note(warning)
        self.connections.set_rows(rows)

    # ------------------------------------------------------------ actions
    def _copy_text(self, text: str) -> None:
        QApplication.clipboard().setText(text)
        Toast.show_message(self, "Copied to clipboard")

    def _report(self) -> Report | None:
        if not all(key in self._sections for key, _t, _f in SECTIONS):
            return None
        return Report([self._sections[key] for key, _t, _f in SECTIONS])

    def export_report(self) -> None:
        report = self._report()
        if report is None:
            Toast.show_message(self, "Collection is still running. Try again in a moment.", kind="error")
            return
        folder = self.settings.get("export/folder", str(Path.home()))
        path, chosen = QFileDialog.getSaveFileName(
            self, "Export report", str(Path(folder) / "system-report.json"),
            "JSON (*.json);;Text (*.txt);;Markdown (*.md)",
        )
        if not path:
            return
        suffix = Path(path).suffix.lower()
        if suffix not in (".json", ".txt", ".md"):
            suffix = {"Text": ".txt", "Markdown": ".md"}.get(chosen.split(" ")[0], ".json")
            path += suffix
        renderers = {".json": report.to_json, ".txt": report.to_text, ".md": report.to_markdown}
        try:
            Path(path).write_text(renderers[suffix](), encoding="utf-8")
        except OSError as exc:
            Toast.show_message(self, f"Could not write the file: {exc.strerror or exc}", kind="error", ms=4000)
            return
        self.settings.set("export/folder", str(Path(path).parent))
        Toast.show_message(self, f"Saved {Path(path).name}")

    def capture_current_page(self):
        """Pixmap of the visible page; scrolling pages are captured in full length."""
        view = self.stack.currentWidget()
        capture = getattr(view, "capture", None)
        return capture() if capture else view.grab()

    def save_screenshot(self) -> None:
        pixmap = self.capture_current_page()
        folder = self.settings.get("screenshot/folder", str(Path.home()))
        page = self.nav.current() or "page"
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        path, _chosen = QFileDialog.getSaveFileName(
            self, "Save screenshot", str(Path(folder) / f"system-info-{page}-{stamp}.png"), "PNG image (*.png)"
        )
        if not path:
            return
        if not path.lower().endswith(".png"):
            path += ".png"
        if not pixmap.save(path, "PNG"):
            Toast.show_message(self, "Could not write the image file.", kind="error", ms=4000)
            return
        self.settings.set("screenshot/folder", str(Path(path).parent))
        Toast.show_message(self, f"Saved {Path(path).name}")

    def closeEvent(self, event) -> None:
        self._timer.stop()
        self.settings.save_geometry(self)
        super().closeEvent(event)
