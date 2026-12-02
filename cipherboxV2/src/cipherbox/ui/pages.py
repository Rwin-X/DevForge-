"""Encrypt and Decrypt pages. One class serves both modes to avoid duplicated UI code.

Several files or folders can be queued. They are processed one after another (each key
derivation uses about 128 MiB of memory, so running them in parallel would not be safe
on small machines) and every item shows its own status and progress.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable, Optional

from PyQt6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core.crypto import (
    KIND_FOLDER,
    decrypt_path,
    default_output_path,
    encrypt_path,
    inspect,
    is_cipherbox_file,
)
from ..core.util import human_size
from .common import role, user_message
from .dialogs import confirm
from .icons import IconButton
from .keyfile_row import KeyFileRow
from .passphrase_dialog import PassphraseDialog
from .queue_view import QueueItem, QueueView
from .settings import Settings
from .strength_meter import StrengthMeter
from .widgets import Card, ElidedLabel, PasswordField, ProgressLine, Toast
from .workers import TaskHandle, run_task

__all__ = ["CipherPage", "role", "user_message"]


def _norm(path: Path) -> str:
    return os.path.normcase(os.path.abspath(path))


def _unique(path: Path, taken: set[str]) -> Path:
    candidate, n = path, 2
    while _norm(candidate) in taken:
        candidate = path.with_name(f"{path.stem} ({n}){path.suffix}")
        n += 1
    return candidate


class CipherPage(QWidget):
    """A queue of sources, credentials, an output location and an action row."""

    def __init__(self, encrypt: bool, settings: Settings, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._encrypt = encrypt
        self._settings = settings
        self._job: Optional[TaskHandle] = None
        self._current: Optional[QueueItem] = None
        self._todo: list[QueueItem] = []
        self._cancelled = False
        self._total = 0
        self._saved = 0
        self._failed = 0
        self._verify = False
        self._out_dir: Optional[Path] = None
        self._custom_output: Optional[Path] = None
        self.setAcceptDrops(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(16)

        title = "Encrypt files or folders" if encrypt else "Decrypt files or folders"
        sub = (
            "Protect data with a password. AES-256-GCM with scrypt key derivation."
            if encrypt
            else "Restore files or folders that were encrypted with CipherBox."
        )
        root.addWidget(role(QLabel(title), "heading"))
        root.addWidget(role(QLabel(sub), "secondary"))

        # Sources
        source_card = Card()
        head = QHBoxLayout()
        head.setSpacing(8)
        self.summary_label = ElidedLabel("Nothing selected")
        self.browse_btn = QPushButton("Files" if encrypt else "Browse")
        self.browse_btn.clicked.connect(self._browse)
        head.addWidget(self.summary_label, 1)
        head.addWidget(self.browse_btn)
        self.folder_btn: Optional[QPushButton] = None
        if encrypt:
            self.folder_btn = QPushButton("Folder")
            self.folder_btn.clicked.connect(self._browse_folder)
            head.addWidget(self.folder_btn)
        self.clear_btn = IconButton("trash", size=32, icon_size=15, tooltip="Clear the list")
        self.clear_btn.clicked.connect(self._clear_queue)
        head.addWidget(self.clear_btn)
        source_card.body.addLayout(head)
        self.queue = QueueView()
        self.queue.changed.connect(self._on_queue_changed)
        source_card.body.addWidget(self.queue)
        root.addWidget(source_card, 1)

        # Credentials
        secret_card = Card()
        password_row = QHBoxLayout()
        password_row.setSpacing(8)
        self.password = PasswordField("Password")
        self.password.textChanged.connect(self._on_password_changed)
        password_row.addWidget(self.password, 1)
        self.generate_btn: Optional[QPushButton] = None
        if encrypt:
            self.generate_btn = QPushButton("Generate")
            self.generate_btn.setToolTip("Create a random passphrase")
            self.generate_btn.clicked.connect(self._generate)
            password_row.addWidget(self.generate_btn)
        secret_card.body.addLayout(password_row)
        self.confirm_field: Optional[PasswordField] = None
        self.meter: Optional[StrengthMeter] = None
        if encrypt:
            self.confirm_field = PasswordField("Confirm password")
            self.confirm_field.textChanged.connect(self._refresh)
            secret_card.body.addWidget(self.confirm_field)
            self.meter = StrengthMeter()
            secret_card.body.addWidget(self.meter)
        self.keyfile = KeyFileRow(settings)
        self.keyfile.changed.connect(self._on_keyfile_changed)
        secret_card.body.addWidget(self.keyfile)
        self.hint_label = role(QLabel(""), "tertiary")
        self.hint_label.setWordWrap(True)
        secret_card.body.addWidget(self.hint_label)
        root.addWidget(secret_card)

        # Output
        out_card = Card()
        out_row = QHBoxLayout()
        out_row.setSpacing(8)
        out_col = QVBoxLayout()
        out_col.setSpacing(4)
        out_col.addWidget(role(QLabel("Output"), "tertiary"))
        self.output_label = ElidedLabel("-")
        out_col.addWidget(self.output_label)
        self.reset_btn = IconButton("refresh", size=28, icon_size=14, tooltip="Use the default location")
        self.reset_btn.clicked.connect(self._reset_output)
        self.reset_btn.hide()
        self.change_btn = QPushButton("Change")
        self.change_btn.clicked.connect(self._choose_output)
        out_row.addLayout(out_col, 1)
        out_row.addWidget(self.reset_btn)
        out_row.addWidget(self.change_btn)
        out_card.body.addLayout(out_row)
        root.addWidget(out_card)

        # Actions
        actions = QHBoxLayout()
        actions.setSpacing(12)
        actions.addStretch(1)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("danger")
        self.cancel_btn.clicked.connect(self._cancel)
        self.cancel_btn.hide()
        self.action_btn = QPushButton("Encrypt" if encrypt else "Decrypt")
        self.action_btn.setObjectName("primary")
        self.action_btn.clicked.connect(self._start)
        actions.addWidget(self.cancel_btn)
        actions.addWidget(self.action_btn)
        root.addLayout(actions)

        self.progress = ProgressLine()
        self.status_label = role(QLabel(""), "tertiary")
        self.status_label.setWordWrap(True)
        root.addWidget(self.progress)
        root.addWidget(self.status_label)

        self._on_queue_changed()

    # ------------------------------------------------------------------ queue

    @property
    def items(self) -> list[QueueItem]:
        return self.queue.items()

    def is_busy(self) -> bool:
        return self._job is not None

    def set_source(self, path: Path) -> None:
        """Replace the queue with a single source."""
        if self._job is not None:
            return
        self.queue.clear()
        self._custom_output = None
        self._out_dir = None
        self.add_sources([Path(path)])

    def add_sources(self, paths: Iterable[Path]) -> int:
        """Add files (and, when encrypting, folders). Returns how many were added."""
        if self._job is not None:
            return 0
        known = {_norm(item.path) for item in self.queue.items()}
        added, problems = 0, []
        for raw in paths:
            path = Path(raw)
            if _norm(path) in known:
                continue
            item, problem = self._make_item(path)
            if item is None:
                problems.append(problem)
                continue
            known.add(_norm(path))
            self.queue.add(item)
            self._settings.set("last_dir", str(path.parent))
            added += 1
        if problems:
            extra = f" (and {len(problems) - 1} more)" if len(problems) > 1 else ""
            Toast.show_message(self.window(), problems[0] + extra, kind="error", ms=5000)
        if added:
            self.status_label.setText("")
        return added

    def _make_item(self, path: Path) -> tuple[Optional[QueueItem], str]:
        try:
            is_dir = path.is_dir()
            exists = path.exists()
            size = 0 if is_dir or not exists else path.stat().st_size
        except OSError as exc:
            return None, f"Cannot read {path.name}: {exc.strerror or exc}"
        if not exists:
            return None, f"{path.name} does not exist."
        if is_dir and not self._encrypt:
            return None, f"{path.name} is a folder. Select encrypted files to decrypt."
        item = QueueItem(path=path, output=default_output_path(path, self._encrypt))
        if self._encrypt:
            if is_dir:
                item.note = "Folder  -  contents are archived and encrypted"
            else:
                item.note = human_size(size)
                if is_cipherbox_file(path):
                    item.note += "  -  already encrypted"
        else:
            header = inspect(path)
            item.header = header
            item.note = human_size(size)
            if header is None:
                item.note += "  -  not a CipherBox file"
                item.ok = False
            else:
                item.note += "  -  encrypted folder" if header.kind == KIND_FOLDER else "  -  encrypted file"
                if header.needs_keyfile:
                    item.note += ", requires a key file"
        return item, ""

    def _clear_queue(self) -> None:
        if self._job is None:
            self._custom_output = None
            self._out_dir = None
            self.queue.clear()

    def _on_queue_changed(self) -> None:
        items = self.queue.items()
        if len(items) != 1:
            self._custom_output = None
        if not items:
            self.summary_label.setText("Nothing selected")
        else:
            self.summary_label.setText("1 item" if len(items) == 1 else f"{len(items)} items")
        self._recompute_outputs()
        self._refresh()

    # ----------------------------------------------------------------- output

    def _recompute_outputs(self) -> None:
        items = self.queue.items()
        taken: set[str] = set()
        for item in items:
            if len(items) == 1 and self._custom_output is not None:
                target = self._custom_output
            else:
                target = default_output_path(item.path, self._encrypt)
                if self._out_dir is not None:
                    target = self._out_dir / target.name
            target = _unique(target, taken)
            taken.add(_norm(target))
            item.output = target
        if not items:
            text = "-"
        elif len(items) == 1:
            text = str(items[0].output)
        else:
            text = str(self._out_dir) if self._out_dir is not None else "Next to each source"
        self.output_label.setText(text)
        self.reset_btn.setVisible(self._out_dir is not None or self._custom_output is not None)

    def set_output_file(self, path: Path) -> None:
        """Choose the output file name (only meaningful with exactly one item)."""
        if self._job is None and len(self.queue.items()) == 1:
            self._custom_output = Path(path)
            self._recompute_outputs()
            self._refresh()

    def set_output_dir(self, path: Optional[Path]) -> None:
        """Write all outputs into one folder instead of next to each source."""
        if self._job is None:
            self._out_dir = Path(path) if path is not None else None
            self._recompute_outputs()
            self._refresh()

    def _choose_output(self) -> None:
        items = self.queue.items()
        if not items or self._job is not None:
            return
        if len(items) == 1:
            chosen, _ = QFileDialog.getSaveFileName(
                self, "Save as", str(items[0].output), "All files (*)",
                options=QFileDialog.Option.DontConfirmOverwrite,
            )
            if chosen:
                self.set_output_file(Path(chosen))
        else:
            start = str(self._out_dir or items[0].path.parent)
            chosen = QFileDialog.getExistingDirectory(self, "Choose the output folder", start)
            if chosen:
                self.set_output_dir(Path(chosen))

    def _reset_output(self) -> None:
        if self._job is None:
            self._custom_output = None
            self._out_dir = None
            self._recompute_outputs()
            self._refresh()

    # ---------------------------------------------------------------- pickers

    def _start_dir(self) -> str:
        return str(self._settings.get("last_dir", str(Path.home())))

    def _browse(self) -> None:
        filters = "All files (*)" if self._encrypt else "CipherBox files (*.cbx);;All files (*)"
        chosen, _ = QFileDialog.getOpenFileNames(self, "Select files", self._start_dir(), filters)
        if chosen:
            self.add_sources([Path(p) for p in chosen])

    def _browse_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Select a folder", self._start_dir())
        if chosen:
            self.add_sources([Path(chosen)])

    def dragEnterEvent(self, event) -> None:
        if self._job is None and self._droppable(event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.add_sources(paths)
            event.acceptProposedAction()

    def _droppable(self, urls) -> bool:
        for url in urls:
            if url.isLocalFile():
                local = Path(url.toLocalFile())
                if local.is_file() or (self._encrypt and local.is_dir()):
                    return True
        return False

    # ------------------------------------------------------------ credentials

    def _generate(self) -> None:
        dialog = PassphraseDialog(self.window())
        if dialog.exec() and dialog.passphrase:
            self.password.setText(dialog.passphrase)
            if self.confirm_field is not None:
                self.confirm_field.setText(dialog.passphrase)
            Toast.show_message(self.window(), "Passphrase set. Make sure you have saved it.", ms=4000)

    def _on_password_changed(self, text: str) -> None:
        if self.meter is not None:
            self.meter.set_password(text)
        self._refresh()

    def _on_keyfile_changed(self) -> None:
        self._refresh()

    # ------------------------------------------------------------------ state

    def _has_key(self) -> bool:
        return self.keyfile.path() is not None

    def _compatible(self, item: QueueItem) -> bool:
        if self._encrypt:
            return True
        return item.header is not None and item.header.needs_keyfile == self._has_key()

    def _pending(self) -> list[QueueItem]:
        return [i for i in self.queue.items() if i.ok and self._compatible(i) and i.state != "done"]

    def _refresh(self, *_args) -> None:
        busy = self._job is not None
        password = self.password.text()
        ready = bool(self._pending())
        hint = ""
        if self._encrypt:
            confirm_text = self.confirm_field.text() if self.confirm_field else ""
            if not password:
                ready = False
            elif self.meter is not None and not self.meter.acceptable:
                hint = "This password is too weak. Choose a stronger one, or use Generate."
                ready = False
            elif confirm_text != password:
                hint = "Passwords do not match." if confirm_text else ""
                ready = False
        else:
            if not password:
                ready = False
            items = self.queue.items()
            bad = [i for i in items if i.ok and not self._compatible(i)]
            if bad:
                if len(items) == 1:
                    hint = (
                        "This file requires a key file."
                        if bad[0].header.needs_keyfile
                        else "This file does not use a key file. Remove it."
                    )
                else:
                    hint = f"{len(bad)} of {len(items)} files do not match the key file setting and will be skipped."
        if not busy:
            self.hint_label.setText(hint)
        self.action_btn.setEnabled(ready and not busy)

    def _set_busy(self, busy: bool) -> None:
        for widget in (self.browse_btn, self.folder_btn, self.clear_btn, self.change_btn, self.reset_btn,
                       self.generate_btn, self.password, self.confirm_field, self.keyfile):
            if widget is not None:
                widget.setEnabled(not busy)
        self.queue.set_locked(busy)
        self.cancel_btn.setVisible(busy)
        self.cancel_btn.setEnabled(busy)
        self.action_btn.setVisible(not busy)
        if not busy:
            self.progress.set_value(0.0)
        self._refresh()

    def lock(self) -> None:
        """Clear secrets after inactivity."""
        if self._job is not None:
            return
        had_secret = bool(self.password.text() or (self.confirm_field and self.confirm_field.text()))
        self.password.clear()
        if self.confirm_field is not None:
            self.confirm_field.clear()
        if had_secret:
            self.status_label.setText("Locked after inactivity. Enter the password again.")

    # -------------------------------------------------------------------- run

    def _start(self) -> None:
        if self._job is not None:
            return
        todo = self._pending()
        if not todo:
            return
        blocked: list[tuple[QueueItem, str]] = []
        runnable: list[QueueItem] = []
        replace: list[QueueItem] = []
        for item in todo:
            out = item.output
            if out.exists():
                folder_out = (not self._encrypt) and item.header is not None and item.header.kind == KIND_FOLDER
                if folder_out or out.is_dir():
                    blocked.append((item, f"{out.name} already exists. Choose another output."))
                    continue
                replace.append(item)
            runnable.append(item)
        if replace:
            text = (
                f"{replace[0].output.name} already exists. Replace it?"
                if len(replace) == 1
                else f"{len(replace)} output files already exist. Replace them?"
            )
            if not confirm(self.window(), "Replace file?", text, ok="Replace", danger=True):
                return
        for item, reason in blocked:
            item.state, item.message = "failed", reason
            self._refresh_row(item)
        if not runnable:
            self.status_label.setText("Failed: " + blocked[0][1] if blocked else "")
            return

        self._todo = list(runnable)
        self._total = len(runnable)
        self._saved = 0
        self._failed = len(blocked)
        self._cancelled = False
        self._verify = self._encrypt and bool(self._settings.get("verify", True, bool))
        self.hint_label.setText("")
        self.progress.set_value(0.0)
        self._run_next()

    def _refresh_row(self, item: QueueItem) -> None:
        row = self.queue.row(item)
        if row is not None:
            row.refresh()

    def _position(self) -> int:
        return self._total - len(self._todo) - 1

    def _run_next(self) -> None:
        if self._cancelled or not self._todo:
            self._finish()
            return
        item = self._todo.pop(0)
        self._current = item
        item.state, item.message = "running", "Deriving key"
        row = self.queue.row(item)
        if row is not None:
            row.refresh()
            row.set_indeterminate()
        self.status_label.setText(f"{self._position() + 1} of {self._total}")

        password = self.password.text()
        keyfile = self.keyfile.path()
        encrypt, verify = self._encrypt, self._verify
        source, dest = item.path, item.output

        def job(ctx):
            warnings: list[str] = []
            if encrypt:
                encrypt_path(source, dest, password, keyfile=keyfile, overwrite=True, verify=verify,
                             progress=ctx.progress, check=ctx.check, warn=warnings.append)
            else:
                decrypt_path(source, dest, password, keyfile=keyfile, overwrite=True,
                             progress=ctx.progress, check=ctx.check)
            return dest, warnings

        self._job = run_task(
            job,
            on_result=self._on_result,
            on_error=self._on_error,
            on_progress=self._on_progress,
            on_done=self._on_done,
            owner=self,
        )
        self._set_busy(True)

    def _cancel(self) -> None:
        if self._job is not None:
            self._cancelled = True
            self._job.cancel()
            self.cancel_btn.setEnabled(False)
            self.status_label.setText("Cancelling")

    def _on_progress(self, fraction: float, message: str) -> None:
        item = self._current
        if item is None or message == "Deriving key":
            return
        item.message = f"{message}  {int(fraction * 100)}%"
        row = self.queue.row(item)
        if row is not None:
            row.refresh()
            row.set_progress(fraction)
        self.progress.set_value(min((self._position() + fraction) / max(self._total, 1), 1.0))
        self.status_label.setText(f"{self._position() + 1} of {self._total}: {item.path.name}")

    def _on_result(self, value) -> None:
        dest, warnings = value
        item = self._current
        self._saved += 1
        if item is not None:
            item.state = "done"
            item.warnings = list(warnings)
            item.message = f"Saved {Path(dest).name}" + (f"  -  {warnings[0]}" if warnings else "")
            self._refresh_row(item)

    def _on_error(self, raw: str) -> None:
        item = self._current
        self._failed += 1
        if item is not None:
            item.state, item.message = "failed", user_message(raw)
            self._refresh_row(item)

    def _on_done(self) -> None:
        self._job = None
        item = self._current
        if item is not None and item.state == "running":  # cancelled before a result arrived
            item.state, item.message = "ready", ""
            self._refresh_row(item)
        self._run_next()

    def _finish(self) -> None:
        last = self._current
        self._current = None
        self._todo = []
        self._set_busy(False)
        if self._cancelled:
            text = "Cancelled" + (f" ({self._saved} saved)" if self._saved else "")
        elif self._total == 1 and self._saved == 1 and last is not None:
            text = f"Saved {last.output.name}" + (f"  -  {last.warnings[0]}" if last.warnings else "")
        elif self._total == 1 and self._failed and last is not None:
            text = f"Failed: {last.message}"
        else:
            text = f"{self._saved} saved" + (f", {self._failed} failed" if self._failed else "")
        self.status_label.setText(text)
        if self._failed == 0 and not self._cancelled and self._saved:
            self.password.clear()
            if self.confirm_field is not None:
                self.confirm_field.clear()
        if not self._cancelled:
            failed = bool(self._failed)
            Toast.show_message(self.window(), text, kind="error" if failed else "info", ms=5000 if failed else 2500)
