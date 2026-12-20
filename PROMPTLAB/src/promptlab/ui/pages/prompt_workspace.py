"""Prompt Workspace: library, structured editor, variables, preview and version history."""

from __future__ import annotations

from PyQt6.QtCore import QSignalBlocker, Qt, QTimer
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (
    QAbstractItemView, QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPlainTextEdit, QPushButton, QScrollArea, QSplitter, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ...core.domain.template import SECTION_KEYS, SECTION_LABELS, PromptSections, render, validate_variables
from ...core.errors import InUseError, PromptLabError
from ..app_dialogs import show_diff
from ..common import Page, fmt_dt, heading, hint, one_line, role_label
from ..dialogs import confirm, prompt
from ..highlight import PromptHighlighter
from ..widgets import EmptyState, SearchField

DRAFT_DELAY_MS = 1200
SHORT_LABELS = {"system": "System", "developer": "Developer", "user_template": "User", "context": "Context",
                "constraints": "Constraints", "output_format": "Output", "examples": "Examples"}
ALL = "__all__"


class PromptWorkspacePage(Page):
    KEY = "prompts"
    WATCH = ("prompts", "projects")

    def __init__(self, ctx, state, parent=None) -> None:  # noqa: ANN001
        super().__init__(ctx, state, parent)
        self._prompt_id: int | None = None
        self._loading = False
        self._values: dict[str, str] = {}
        self._var_inputs: dict[str, QLineEdit] = {}
        self._draft_timer = QTimer(self)
        self._draft_timer.setSingleShot(True)
        self._draft_timer.timeout.connect(self._autosave_draft)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        split = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(split)
        split.addWidget(self._build_library())
        split.addWidget(self._build_editor())
        split.addWidget(self._build_side())
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setStretchFactor(2, 0)
        split.setSizes([270, 640, 360])

    # ================= construction =================

    def _build_library(self) -> QWidget:
        box = QWidget()
        col = QVBoxLayout(box)
        col.setContentsMargins(16, 14, 8, 14)
        col.setSpacing(8)
        self.project_combo = QComboBox()
        self.project_combo.currentIndexChanged.connect(self._on_project_changed)
        self.search = SearchField("Search prompts, tags, text")
        self.search.textChanged.connect(lambda _t: self._reload_tree())
        self.tag_combo = QComboBox()
        self.tag_combo.currentIndexChanged.connect(lambda _i: self._reload_tree())
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.itemSelectionChanged.connect(self._on_tree_select)
        buttons = QHBoxLayout()
        self.btn_new = QPushButton("New")
        self.btn_new.setObjectName("primary")
        self.btn_dup = QPushButton("Duplicate")
        self.btn_del = QPushButton("Delete")
        self.btn_del.setObjectName("danger")
        self.btn_new.clicked.connect(self.new_prompt)
        self.btn_dup.clicked.connect(self.duplicate_prompt)
        self.btn_del.clicked.connect(self.delete_prompt)
        for b in (self.btn_new, self.btn_dup, self.btn_del):
            buttons.addWidget(b)
        col.addWidget(self.project_combo)
        col.addWidget(self.search)
        col.addWidget(self.tag_combo)
        col.addWidget(self.tree, 1)
        col.addLayout(buttons)
        return box

    def _build_editor(self) -> QWidget:
        self.editor_stack = QVBoxLayout()
        host = QWidget()
        host.setLayout(self.editor_stack)
        self.editor_stack.setContentsMargins(8, 14, 8, 14)
        self.editor_stack.setSpacing(8)

        self.empty = EmptyState("edit", "No prompt selected", "Create a prompt or pick one from the library.")
        self.empty.set_action("New prompt", self.new_prompt)
        self.editor_stack.addWidget(self.empty)

        self.editor_box = QWidget()
        col = QVBoxLayout(self.editor_box)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(8)
        details = QFormLayout()
        details.setSpacing(6)
        self.title_edit = QLineEdit()
        self.folder_edit = QLineEdit()
        self.folder_edit.setPlaceholderText("folder/subfolder")
        self.tags_edit = QLineEdit()
        self.tags_edit.setPlaceholderText("comma separated tags")
        for w in (self.title_edit, self.folder_edit, self.tags_edit):
            w.editingFinished.connect(self._save_details)
        details.addRow("Title", self.title_edit)
        row = QHBoxLayout()
        row.addWidget(self.folder_edit, 1)
        row.addWidget(self.tags_edit, 1)
        details.addRow("Folder / tags", row)
        col.addLayout(details)

        self.tabs = QTabWidget()
        self.tabs.setUsesScrollButtons(False)
        self.tabs.tabBar().setExpanding(True)
        self.tabs.setStyleSheet("QTabBar::tab { padding: 8px 6px; }")
        self.editors: dict[str, QPlainTextEdit] = {}
        self._highlighters = []
        for key in SECTION_KEYS:
            edit = QPlainTextEdit()
            edit.setObjectName("editor")
            edit.setTabChangesFocus(False)
            edit.setPlaceholderText(self._placeholder(key))
            self._highlighters.append(PromptHighlighter(edit.document()))
            edit.textChanged.connect(self._on_text_changed)
            self.editors[key] = edit
            self.tabs.addTab(edit, SHORT_LABELS[key])
            self.tabs.setTabToolTip(len(self.editors) - 1, SECTION_LABELS[key])
        col.addWidget(self.tabs, 1)

        actions = QHBoxLayout()
        self.status = QLabel("")
        self.status.setObjectName("tertiary")
        self.btn_discard = QPushButton("Discard draft")
        self.btn_version = QPushButton("Save version")
        self.btn_version.setObjectName("primary")
        self.btn_discard.clicked.connect(self.discard_draft)
        self.btn_version.clicked.connect(self.save_version)
        actions.addWidget(self.status, 1)
        actions.addWidget(self.btn_discard)
        actions.addWidget(self.btn_version)
        col.addLayout(actions)
        self.editor_stack.addWidget(self.editor_box)
        self.editor_box.hide()
        return host

    def _build_side(self) -> QWidget:
        self.side = QTabWidget()
        # variables
        vars_page = QWidget()
        vcol = QVBoxLayout(vars_page)
        vcol.setContentsMargins(10, 10, 14, 10)
        vcol.addWidget(hint("Values used for the preview. They are not saved with the prompt."))
        self.var_warnings = role_label("", "warning")
        vcol.addWidget(self.var_warnings)
        self.var_form_host = QWidget()
        self.var_form = QFormLayout(self.var_form_host)
        self.var_form.setSpacing(6)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(scroll.Shape.NoFrame)
        scroll.setWidget(self.var_form_host)
        vcol.addWidget(scroll, 1)
        self.side.addTab(vars_page, "Variables")
        # preview
        prev = QWidget()
        pcol = QVBoxLayout(prev)
        pcol.setContentsMargins(10, 10, 14, 10)
        self.preview_missing = role_label("", "warning")
        self.preview_system = QPlainTextEdit()
        self.preview_user = QPlainTextEdit()
        for w in (self.preview_system, self.preview_user):
            w.setReadOnly(True)
            w.setObjectName("editor")
        copy = QPushButton("Copy rendered prompt")
        copy.clicked.connect(self._copy_rendered)
        pcol.addWidget(self.preview_missing)
        pcol.addWidget(heading("System message", secondary=True))
        pcol.addWidget(self.preview_system, 1)
        pcol.addWidget(heading("User message", secondary=True))
        pcol.addWidget(self.preview_user, 2)
        pcol.addWidget(copy)
        self.side.addTab(prev, "Preview")
        # versions
        ver = QWidget()
        vv = QVBoxLayout(ver)
        vv.setContentsMargins(10, 10, 14, 10)
        self.version_list = QListWidget()
        self.version_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        vv.addWidget(hint("Versions are immutable snapshots. Restoring copies an old version forward as a new one."))
        vv.addWidget(self.version_list, 1)
        brow = QHBoxLayout()
        self.btn_compare = QPushButton("Compare")
        self.btn_restore = QPushButton("Restore")
        self.btn_compare.clicked.connect(self.compare_versions)
        self.btn_restore.clicked.connect(self.restore_version)
        brow.addWidget(self.btn_compare)
        brow.addWidget(self.btn_restore)
        vv.addLayout(brow)
        vv.addWidget(hint("Select two versions to compare them, or one version to compare it with the working copy."))
        self.side.addTab(ver, "Versions")
        self.side.setMinimumWidth(320)
        return self.side

    @staticmethod
    def _placeholder(key: str) -> str:
        return {"system": "Role and behavior of the assistant.",
                "developer": "Operational instructions from the application developer.",
                "user_template": "The task. Use {{variables}} for values supplied at run time.",
                "context": "Background material the model should use.",
                "constraints": "Limits: length, scope, forbidden content.",
                "output_format": "Exact format of the answer.",
                "examples": "Worked examples of input and output."}[key]

    # ================= data =================

    def refresh(self) -> None:
        with QSignalBlocker(self.project_combo):
            current = self.project_combo.currentData()
            self.project_combo.clear()
            self.project_combo.addItem("All projects", ALL)
            for project in self.ctx.projects.list():
                self.project_combo.addItem(project.name + (" [demo]" if project.is_demo else ""), project.id)
            wanted = self.state.current_project_id if self.state.current_project_id else current
            idx = self.project_combo.findData(wanted)
            self.project_combo.setCurrentIndex(idx if idx >= 0 else 0)
        with QSignalBlocker(self.tag_combo):
            selected = self.tag_combo.currentData()
            self.tag_combo.clear()
            self.tag_combo.addItem("All tags", None)
            for tag in self.ctx.prompts.list_tags():
                self.tag_combo.addItem(f"tag: {tag}", tag)
            idx = self.tag_combo.findData(selected)
            self.tag_combo.setCurrentIndex(max(idx, 0))
        self._reload_tree()

    def _project_filter(self) -> int | None:
        data = self.project_combo.currentData()
        return None if data in (None, ALL) else int(data)

    def _on_project_changed(self) -> None:
        pid = self._project_filter()
        if pid is not None:
            self.state.current_project_id = pid
        self._reload_tree()

    def _reload_tree(self, select_id: int | None = None) -> None:
        keep = select_id if select_id is not None else self._prompt_id
        prompts = self.ctx.prompts.list_prompts(project_id=self._project_filter(), tag=self.tag_combo.currentData(),
                                                query=self.search.text() or None)
        with QSignalBlocker(self.tree):
            self.tree.clear()
            folders: dict[str, QTreeWidgetItem] = {}

            def folder_item(path: str) -> QTreeWidgetItem | None:
                if not path:
                    return None
                if path in folders:
                    return folders[path]
                parent_path, _, name = path.rpartition("/")
                item = QTreeWidgetItem([name])
                item.setData(0, Qt.ItemDataRole.UserRole, None)
                parent = folder_item(parent_path)
                (parent or self.tree.invisibleRootItem()).addChild(item)
                item.setExpanded(True)
                folders[path] = item
                return item

            target = None
            for p in prompts:
                parent = folder_item(p.folder) or self.tree.invisibleRootItem()
                label = f"{p.title}   v{p.latest_version}" + ("  (draft)" if p.has_draft else "")
                item = QTreeWidgetItem([label])
                item.setData(0, Qt.ItemDataRole.UserRole, p.id)
                parent.addChild(item)
                if p.id == keep:
                    target = item
            if target is not None:
                self.tree.setCurrentItem(target)
        if target is None and keep is not None and self._prompt_id == keep:
            self._show_editor(False)
            self._prompt_id = None
        elif target is not None and self._prompt_id != keep:
            self._load_prompt(keep)

    def _on_tree_select(self) -> None:
        items = self.tree.selectedItems()
        pid = items[0].data(0, Qt.ItemDataRole.UserRole) if items else None
        if pid is None or pid == self._prompt_id:
            return
        self._flush_draft()
        self._load_prompt(int(pid))

    def _show_editor(self, show: bool) -> None:
        self.editor_box.setVisible(show)
        self.empty.setVisible(not show)
        self.side.setEnabled(show)
        self.btn_dup.setEnabled(show)
        self.btn_del.setEnabled(show)

    def _load_prompt(self, prompt_id: int) -> None:
        try:
            summary = self.ctx.prompts.get_summary(prompt_id)
            sections, source = self.ctx.prompts.get_editable_sections(prompt_id)
        except PromptLabError as exc:
            self.fail(exc)
            return
        self._loading = True
        self._prompt_id = prompt_id
        self.title_edit.setText(summary.title)
        self.folder_edit.setText(summary.folder)
        self.tags_edit.setText(", ".join(summary.tags))
        for key, edit in self.editors.items():
            edit.setPlainText(getattr(sections, key))
        self._loading = False
        first = next((i for i, k in enumerate(SECTION_KEYS) if getattr(sections, k).strip()), SECTION_KEYS.index("user_template"))
        self.tabs.setCurrentIndex(first)
        self._show_editor(True)
        self.status.setText("Unsaved draft restored" if source == "draft" else f"Saved: {source}")
        self._reload_versions()
        self._update_variables()

    # ================= editing =================

    def _sections(self) -> PromptSections:
        return PromptSections(**{k: e.toPlainText() for k, e in self.editors.items()})

    def _on_text_changed(self) -> None:
        if self._loading or self._prompt_id is None:
            return
        self.status.setText("Editing...")
        self._draft_timer.start(DRAFT_DELAY_MS)
        self._update_variables()

    def _autosave_draft(self) -> None:
        if self._prompt_id is None:
            return
        try:
            self.ctx.prompts.save_draft(self._prompt_id, self._sections())
            self.status.setText("Draft saved (not yet a version)")
        except PromptLabError as exc:
            self.fail(exc)

    def _flush_draft(self) -> None:
        if self._draft_timer.isActive():
            self._draft_timer.stop()
            self._autosave_draft()

    def save_version(self) -> None:
        if self._prompt_id is None:
            return
        self._draft_timer.stop()
        note = prompt(self, "Save version", "Describe this change (optional):", ok="Save")
        if note is None:
            return
        try:
            result = self.ctx.prompts.save_version(self._prompt_id, self._sections(), note)
        except PromptLabError as exc:
            self.fail(exc)
            return
        if result.created:
            self.toast(f"Saved as v{result.version.version_number}", "success")
            self.status.setText(f"Saved: v{result.version.version_number}")
        else:
            self.toast("No meaningful change; no new version was created", "info")
            self.status.setText(f"Saved: v{result.version.version_number}")
        self._reload_versions()
        self._reload_tree(self._prompt_id)
        self.notify("prompts")

    def discard_draft(self) -> None:
        if self._prompt_id is None:
            return
        if confirm(self, "Discard draft", "Discard unsaved changes and reload the latest saved version?", ok="Discard", danger=True):
            self._draft_timer.stop()
            self.ctx.prompts.discard_draft(self._prompt_id)
            pid = self._prompt_id
            self._load_prompt(pid)
            self._reload_tree(pid)

    def _save_details(self) -> None:
        if self._loading or self._prompt_id is None:
            return
        try:
            self.ctx.prompts.update_details(self._prompt_id, self.title_edit.text(), "", self.folder_edit.text())
            self.ctx.prompts.set_tags(self._prompt_id, [t for t in self.tags_edit.text().split(",")])
        except PromptLabError as exc:
            self.fail(exc)
            return
        self._reload_tree(self._prompt_id)
        self.notify("prompts")

    # ================= variables and preview =================

    def _update_variables(self) -> None:
        sections = self._sections()
        report = validate_variables(sections, self._values)
        names = report.variables
        if list(self._var_inputs) != names:
            while self.var_form.rowCount():
                self.var_form.removeRow(0)
            self._var_inputs = {}
            for name in names:
                edit = QLineEdit(self._values.get(name, ""))
                edit.setPlaceholderText(f"value for {{{{{name}}}}}")
                edit.textChanged.connect(self._on_var_changed)
                self._var_inputs[name] = edit
                self.var_form.addRow(name, edit)
            if not names:
                self.var_form.addRow(hint("This prompt has no variables."))
        issues = []
        if report.reserved:
            issues.append("Reserved names are never substituted: " + ", ".join(report.reserved))
        if report.malformed:
            issues.append("Malformed placeholders: " + ", ".join(report.malformed))
        if report.missing:
            issues.append("No preview value for: " + ", ".join(report.missing))
        self.var_warnings.setText("\n".join(issues))
        self.var_warnings.setVisible(bool(issues))
        rendered = render(sections, self._values)
        self.preview_system.setPlainText(rendered.system)
        self.preview_user.setPlainText(rendered.user)
        self.preview_missing.setText("Unresolved variables stay visible as placeholders: " + ", ".join(rendered.missing) if rendered.missing else "")
        self.preview_missing.setVisible(bool(rendered.missing))

    def _on_var_changed(self) -> None:
        for name, edit in self._var_inputs.items():
            self._values[name] = edit.text()
        rendered = render(self._sections(), self._values)
        self.preview_system.setPlainText(rendered.system)
        self.preview_user.setPlainText(rendered.user)
        self.preview_missing.setText("Unresolved variables stay visible as placeholders: " + ", ".join(rendered.missing) if rendered.missing else "")
        self.preview_missing.setVisible(bool(rendered.missing))

    def _copy_rendered(self) -> None:
        QGuiApplication.clipboard().setText(render(self._sections(), self._values).as_text())
        self.toast("Rendered prompt copied", "success")

    # ================= versions =================

    def _reload_versions(self) -> None:
        self.version_list.clear()
        if self._prompt_id is None:
            return
        for v in self.ctx.prompts.list_versions(self._prompt_id):
            tag = "" if v.source == "manual" else f"  [{v.source}]"
            item = QListWidgetItem(f"v{v.version_number}   {fmt_dt(v.created_at)}{tag}\n{one_line(v.note, 60) or '(no note)'}")
            item.setData(Qt.ItemDataRole.UserRole, v.id)
            self.version_list.addItem(item)

    def _selected_versions(self) -> list[int]:
        return [i.data(Qt.ItemDataRole.UserRole) for i in self.version_list.selectedItems()]

    def compare_versions(self) -> None:
        ids = self._selected_versions()
        if self._prompt_id is None or not ids or len(ids) > 2:
            self.toast("Select one or two versions", "info")
            return
        try:
            if len(ids) == 2:
                a, b = sorted(ids)
                diffs = self.ctx.prompts.diff_versions(a, b)
                title = "Compare versions"
            else:
                version = self.ctx.prompts.get_version(ids[0])
                diffs = self.ctx.prompts.diff_sections(version.sections, self._sections(), f"v{version.version_number}", "working copy")
                title = f"v{version.version_number} compared with working copy"
        except PromptLabError as exc:
            self.fail(exc)
            return
        show_diff(self, title, diffs)

    def restore_version(self) -> None:
        ids = self._selected_versions()
        if self._prompt_id is None or len(ids) != 1:
            self.toast("Select exactly one version to restore", "info")
            return
        if not confirm(self, "Restore version", "Copy this version forward as a new version? Existing versions are kept.", ok="Restore"):
            return
        try:
            result = self.ctx.prompts.restore_version(self._prompt_id, ids[0])
        except PromptLabError as exc:
            self.fail(exc)
            return
        self.toast("Restored" if result.created else "That version is already the latest", "success")
        pid = self._prompt_id
        self._load_prompt(pid)
        self._reload_tree(pid)
        self.notify("prompts")

    # ================= library actions =================

    def _target_project(self) -> int | None:
        pid = self._project_filter() or self.state.current_project_id
        projects = self.ctx.projects.list()
        if pid and any(p.id == pid for p in projects):
            return pid
        if projects:
            return projects[0].id
        name = prompt(self, "First project", "Create a project to hold your prompts:", text="My project", ok="Create")
        if not name:
            return None
        try:
            project = self.ctx.projects.create(name)
        except PromptLabError as exc:
            self.fail(exc)
            return None
        self.state.current_project_id = project.id
        self.notify("projects")
        return project.id

    def new_prompt(self) -> None:
        project_id = self._target_project()
        if project_id is None:
            return
        title = prompt(self, "New prompt", "Prompt title:", ok="Create")
        if not title:
            return
        folder = self.folder_edit.text() if self._prompt_id else ""
        try:
            created = self.ctx.prompts.create_prompt(project_id, title, folder=folder)
        except PromptLabError as exc:
            self.fail(exc)
            return
        self.state.current_project_id = project_id
        self.notify("prompts")
        self.search.clear()
        self.refresh()
        self._reload_tree(created.id)
        self._load_prompt(created.id)
        self.tabs.setCurrentIndex(SECTION_KEYS.index("user_template"))
        self.editors["user_template"].setFocus()

    def duplicate_prompt(self) -> None:
        if self._prompt_id is None:
            return
        self._flush_draft()
        try:
            copy = self.ctx.prompts.duplicate_prompt(self._prompt_id)
        except PromptLabError as exc:
            self.fail(exc)
            return
        self.notify("prompts")
        self._reload_tree(copy.id)
        self._load_prompt(copy.id)
        self.toast("Prompt duplicated", "success")

    def delete_prompt(self) -> None:
        if self._prompt_id is None:
            return
        pid = self._prompt_id
        if not confirm(self, "Delete prompt", f"Delete '{self.title_edit.text()}' and all of its versions?", ok="Delete", danger=True):
            return
        try:
            try:
                self.ctx.prompts.delete_prompt(pid)
            except InUseError as exc:
                if not confirm(self, "Delete experiment history too?",
                               f"{exc} Deleting this prompt will permanently delete those runs and their evaluations as well.",
                               ok="Delete everything", danger=True):
                    return
                self.ctx.prompts.delete_prompt(pid, force=True)
        except PromptLabError as exc:
            self.fail(exc)
            return
        self._draft_timer.stop()
        self._prompt_id = None
        self._show_editor(False)
        self.notify("prompts")
        self.notify("experiments")
        self._reload_tree()

    # ================= external navigation =================

    def handle_payload(self, payload: dict) -> None:
        if payload.get("new"):
            self.new_prompt()
        if "query" in payload:
            self.search.setText(payload["query"])
        if payload.get("open_prompt"):
            self._reload_tree(int(payload["open_prompt"]))
            self._load_prompt(int(payload["open_prompt"]))

    def deactivate(self) -> None:
        self._flush_draft()
        super().deactivate()
