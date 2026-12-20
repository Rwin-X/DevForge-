"""Settings: appearance, defaults, database, backup, export, logging and application information."""

from __future__ import annotations

import platform
import sys
from datetime import datetime
from pathlib import Path

import sqlalchemy
from PyQt6.QtCore import PYQT_VERSION_STR, QT_VERSION_STR, QSignalBlocker, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from ... import __version__
from ...core.redaction import set_log_level
from ...core.secrets import KeyringSecretStore
from ...core.services.exports import export_all_json
from .. import theme
from ..common import Page, heading, hint
from ..dialogs import confirm
from ..widgets import Card


def _card(title: str) -> tuple[Card, QVBoxLayout]:
    card = Card()
    col = card.layout()
    col.addWidget(heading(title, secondary=True))
    return card, col


class SettingsPage(Page):
    KEY = "settings"
    WATCH = ("models", "settings")

    def __init__(self, ctx, state, parent=None) -> None:  # noqa: ANN001
        super().__init__(ctx, state, parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)
        host = QWidget()
        scroll.setWidget(host)
        col = QVBoxLayout(host)
        col.setContentsMargins(20, 14, 20, 20)
        col.setSpacing(12)
        col.addWidget(self._appearance())
        col.addWidget(self._providers())
        col.addWidget(self._defaults())
        col.addWidget(self._database())
        col.addWidget(self._logging())
        col.addWidget(self._about())
        col.addStretch(1)

    # ---- sections ----

    def _appearance(self) -> QWidget:
        card, col = _card("Appearance")
        self.accent = QComboBox()
        for name, value in theme.ACCENT_PRESETS.items():
            self.accent.addItem(name, value)
        self.accent.currentIndexChanged.connect(self._on_accent)
        form = QFormLayout()
        form.addRow("Accent color", self.accent)
        col.addLayout(form)
        col.addWidget(hint("The interface uses one dark theme with a single accent color. Accent changes apply the next time PROMPTLAB starts."))
        return card

    def _providers(self) -> QWidget:
        card, col = _card("API providers and keys")
        self.store_label = QLabel("")
        self.store_label.setWordWrap(True)
        col.addWidget(self.store_label)
        self.provider_summary = QLabel("")
        self.provider_summary.setObjectName("secondary")
        self.provider_summary.setWordWrap(True)
        col.addWidget(self.provider_summary)
        btn = QPushButton("Manage models and API keys")
        btn.clicked.connect(lambda: self.state.navigate.emit("models", None))
        col.addWidget(btn, 0)
        col.addWidget(hint("Keys are stored in the operating system credential store only. They are never written to the database, exports, backups or logs."))
        return card

    def _defaults(self) -> QWidget:
        card, col = _card("Defaults")
        form = QFormLayout()
        self.default_model = QComboBox()
        self.eval_model = QComboBox()
        self.temperature = QDoubleSpinBox()
        self.temperature.setRange(0.0, 2.0)
        self.temperature.setSingleStep(0.1)
        self.max_tokens = QSpinBox()
        self.max_tokens.setRange(1, 200_000)
        self.timeout = QSpinBox()
        self.timeout.setRange(1, 900)
        self.timeout.setSuffix(" s")
        form.addRow("Default model", self.default_model)
        form.addRow("Default evaluator model", self.eval_model)
        form.addRow("Temperature for new models", self.temperature)
        form.addRow("Max output tokens for new models", self.max_tokens)
        form.addRow("Request timeout for new models", self.timeout)
        col.addLayout(form)
        save = QPushButton("Save defaults")
        save.setObjectName("primary")
        save.clicked.connect(self._save_defaults)
        col.addWidget(save, 0)
        return card

    def _database(self) -> QWidget:
        card, col = _card("Database, backup and export")
        self.db_path = QLabel("")
        self.db_path.setObjectName("mono")
        self.db_path.setWordWrap(True)
        self.db_path.setTextInteractionFlags(self.db_path.textInteractionFlags() | self.db_path.textInteractionFlags().TextSelectableByMouse)
        col.addWidget(self.db_path)
        row = QHBoxLayout()
        change = QPushButton("Change location")
        reset = QPushButton("Use default location")
        change.clicked.connect(self._change_db)
        reset.clicked.connect(self._reset_db)
        row.addWidget(change)
        row.addWidget(reset)
        row.addStretch(1)
        col.addLayout(row)
        col.addWidget(hint("A new location applies at the next start and begins as an empty database; the current one is not moved. "
                           "To carry data over, create a backup and restore it after switching."))
        row2 = QHBoxLayout()
        backup = QPushButton("Create backup")
        restore = QPushButton("Restore from backup")
        restore.setObjectName("danger")
        export = QPushButton("Export all data (JSON)")
        backup.clicked.connect(self._backup)
        restore.clicked.connect(self._restore)
        export.clicked.connect(self._export_all)
        for b in (backup, restore, export):
            row2.addWidget(b)
        row2.addStretch(1)
        col.addLayout(row2)
        col.addWidget(hint("Restoring replaces all current data. A safety copy of the current database is saved to the backups folder first."))
        return card

    def _logging(self) -> QWidget:
        card, col = _card("Logging")
        self.log_level = QComboBox()
        for level in ("DEBUG", "INFO", "WARNING", "ERROR"):
            self.log_level.addItem(level, level)
        self.log_level.currentIndexChanged.connect(self._on_log_level)
        open_btn = QPushButton("Open log folder")
        open_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.ctx.paths.log_dir))))
        row = QHBoxLayout()
        row.addWidget(QLabel("Level"))
        row.addWidget(self.log_level)
        row.addWidget(open_btn)
        row.addStretch(1)
        col.addLayout(row)
        col.addWidget(hint("Logs rotate automatically. Credentials and bearer tokens are redacted from every log line."))
        return card

    def _about(self) -> QWidget:
        card, col = _card("About")
        info = QLabel(f"PROMPTLAB {__version__}\nPython {sys.version.split()[0]} on {platform.system()}   Qt {QT_VERSION_STR}   PyQt {PYQT_VERSION_STR}   "
                      f"SQLAlchemy {sqlalchemy.__version__}\nData folder: {self.ctx.paths.data_dir}")
        info.setObjectName("secondary")
        info.setWordWrap(True)
        col.addWidget(info)
        col.addWidget(hint("Licensed under the GNU GPL v3 (required by the PyQt6 license). See the LICENSE file."))
        return card

    # ---- data ----

    def refresh(self) -> None:
        settings = self.ctx.settings.all()
        with QSignalBlocker(self.accent):
            self.accent.setCurrentIndex(max(self.accent.findData(settings["accent"]), 0))
        models = self.ctx.models.list_models()
        for combo, key, none_label in ((self.default_model, "default_model_id", "None"), (self.eval_model, "evaluator_model_id", "None")):
            with QSignalBlocker(combo):
                combo.clear()
                combo.addItem(none_label, None)
                for m in models:
                    combo.addItem(m.label, m.id)
                combo.setCurrentIndex(max(combo.findData(settings.get(key)), 0))
        self.temperature.setValue(float(settings["default_temperature"]))
        self.max_tokens.setValue(int(settings["default_max_output_tokens"]))
        self.timeout.setValue(int(settings["default_timeout_s"]))
        with QSignalBlocker(self.log_level):
            self.log_level.setCurrentIndex(max(self.log_level.findData(settings["log_level"]), 0))
        self.db_path.setText(str(self.ctx.db.path))
        if self.ctx.models.secrets_available:
            kind = "operating system credential store" if isinstance(self.ctx.secrets, KeyringSecretStore) else "in-memory store (session only)"
            self.store_label.setText(f"Credential storage: available ({kind}).")
            self.store_label.setObjectName("accent")
        else:
            self.store_label.setText("Credential storage: no operating system credential store was found, so API keys cannot be saved.")
            self.store_label.setObjectName("warning")
        self.store_label.style().unpolish(self.store_label)
        self.store_label.style().polish(self.store_label)
        enabled = sum(1 for m in models if m.enabled)
        missing = [m.display_name for m in models if m.enabled and not m.has_key and m.provider in ("openai", "anthropic", "gemini")]
        text = f"{len(models)} model(s) configured, {enabled} enabled."
        if missing:
            text += " Missing keys: " + ", ".join(missing) + "."
        self.provider_summary.setText(text)

    # ---- actions ----

    def _on_accent(self) -> None:
        self.ctx.settings.set("accent", self.accent.currentData())
        self.toast("Accent saved; restart to apply", "info")

    def _save_defaults(self) -> None:
        s = self.ctx.settings
        s.set("default_model_id", self.default_model.currentData())
        s.set("evaluator_model_id", self.eval_model.currentData())
        s.set("default_temperature", self.temperature.value())
        s.set("default_max_output_tokens", self.max_tokens.value())
        s.set("default_timeout_s", self.timeout.value())
        self.toast("Defaults saved", "success")
        self.notify("settings")

    def _on_log_level(self) -> None:
        level = self.log_level.currentData()
        self.ctx.settings.set("log_level", level)
        set_log_level(level)

    def _ui_settings(self):  # noqa: ANN202
        return getattr(self.window(), "ui_settings", None)

    def _change_db(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Choose database file", str(self.ctx.db.path), "SQLite database (*.db)")
        ui = self._ui_settings()
        if path and ui is not None:
            ui.set("db_path", path)
            self.toast("Database location saved; restart to apply", "info")

    def _reset_db(self) -> None:
        ui = self._ui_settings()
        if ui is not None:
            ui.set("db_path", "")
            self.toast("Default location will be used after restart", "info")

    def _backup(self) -> None:
        default = str(self.ctx.paths.backup_dir / f"promptlab-{datetime.now():%Y%m%d-%H%M%S}.db")
        path, _ = QFileDialog.getSaveFileName(self, "Create backup", default, "SQLite database (*.db)")
        if path:
            self.run_bg(lambda _c: self.ctx.db.backup(Path(path)), on_result=lambda p: self.toast("Backup created", "success"), label="Creating backup")

    def _restore(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Restore from backup", str(self.ctx.paths.backup_dir), "SQLite database (*.db)")
        if not path:
            return
        if not confirm(self, "Restore backup", "This replaces ALL current data with the contents of the selected backup. "
                       "A safety copy of the current database is saved first.", ok="Restore", danger=True):
            return

        def done(safety) -> None:  # noqa: ANN001
            self.toast("Backup restored" + (" (safety copy saved)" if safety else ""), "success")
            self.notify("all")

        self.run_bg(lambda _c: self.ctx.db.restore(Path(path), self.ctx.paths.backup_dir), on_result=done,
                    on_error=lambda m: self.fail(m), label="Restoring backup")

    def _export_all(self) -> None:
        default = str(self.ctx.paths.export_dir / f"promptlab-export-{datetime.now():%Y%m%d}.json")
        path, _ = QFileDialog.getSaveFileName(self, "Export all data", default, "JSON (*.json)")
        if path:
            self.run_bg(lambda _c: export_all_json(self.ctx, Path(path)),
                        on_result=lambda s: self.toast(f"Exported {s['prompts']} prompts and {s['experiments']} experiments", "success"),
                        label="Exporting data")
