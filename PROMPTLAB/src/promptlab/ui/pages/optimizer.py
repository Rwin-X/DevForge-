"""Prompt Optimizer: analyze, propose, review changes, save a separate version, compare A/B."""

from __future__ import annotations

from PyQt6.QtCore import QSignalBlocker, Qt
from PyQt6.QtWidgets import (
    QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QScrollArea,
    QSplitter, QTextBrowser, QVBoxLayout, QWidget, QFrame,
)

from ...core.domain.template import SECTION_LABELS, PromptSections
from ...core.errors import PromptLabError, ValidationFailure
from ...core.experiments.runner import ExperimentSpec
from ...core.services.evaluation_service import EvaluationConfig
from ...core.services.optimizer import OBJECTIVES, apply_changes, removed_variables
from ..app_dialogs import diff_html
from ..common import Page, fmt_cost, fmt_ms, fmt_pct, fmt_score, heading, hint, one_line, role_label
from ..dialogs import prompt
from ..models import Column, build_table
from ..rule_editor import RuleEditor
from ..widgets import Card, ProgressLine

SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}


class OptimizerPage(Page):
    KEY = "optimizer"
    WATCH = ("prompts", "models", "datasets")

    def __init__(self, ctx, state, parent=None) -> None:  # noqa: ANN001
        super().__init__(ctx, state, parent)
        self._proposal = None
        self._base_sections: PromptSections | None = None
        self._new_version_id: int | None = None
        self._base_version_id: int | None = None  # pinned when a proposal is generated
        self._ab_experiment: int | None = None
        self._handle = None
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
        col.addWidget(role_label("The optimizer never edits your prompt. Accepted changes are saved as a new version, and the original version "
                                 "stays untouched. Suggestions come from a language model: review every change before accepting it.", "info"))
        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(self._build_setup())
        split.addWidget(self._build_proposal())
        split.setSizes([380, 760])
        split.setMinimumHeight(430)
        col.addWidget(split)
        col.addWidget(self._build_ab())

    # ================= construction =================

    def _build_setup(self) -> QWidget:
        card = Card()
        col = card.layout()
        col.addWidget(heading("1. Choose and analyze", secondary=True))
        form = QFormLayout()
        self.prompt_combo = QComboBox()
        self.prompt_combo.currentIndexChanged.connect(self._on_prompt)
        self.version_combo = QComboBox()
        self.objective_combo = QComboBox()
        for key, (label, _g) in OBJECTIVES.items():
            self.objective_combo.addItem(label, key)
        self.model_combo = QComboBox()
        form.addRow("Prompt", self.prompt_combo)
        form.addRow("Version", self.version_combo)
        form.addRow("Objective", self.objective_combo)
        form.addRow("Optimizer model", self.model_combo)
        col.addLayout(form)
        row = QHBoxLayout()
        self.analyze_btn = QPushButton("Analyze structure")
        self.propose_btn = QPushButton("Generate proposal")
        self.propose_btn.setObjectName("primary")
        self.analyze_btn.clicked.connect(self.analyze)
        self.propose_btn.clicked.connect(self.propose)
        row.addWidget(self.analyze_btn)
        row.addWidget(self.propose_btn)
        col.addLayout(row)
        self.findings = QListWidget()
        self.findings.setMinimumHeight(170)
        col.addWidget(heading("Structure findings", secondary=True))
        col.addWidget(self.findings, 1)
        col.addWidget(hint("Findings are deterministic observations about structure (missing sections, vague wording, malformed placeholders). "
                           "They are not a quality score."))
        self.setup_status = QLabel("")
        self.setup_status.setObjectName("tertiary")
        self.setup_status.setWordWrap(True)
        col.addWidget(self.setup_status)
        return card

    def _build_proposal(self) -> QWidget:
        card = Card()
        col = card.layout()
        col.addWidget(heading("2. Review proposed changes", secondary=True))
        self.summary = QLabel("No proposal yet.")
        self.summary.setWordWrap(True)
        col.addWidget(self.summary)
        self.changes = QListWidget()
        self.changes.setMaximumHeight(130)
        self.changes.currentItemChanged.connect(self._show_change)
        self.changes.itemChanged.connect(lambda _i: self._update_warning())
        col.addWidget(self.changes)
        self.diff = QTextBrowser()
        self.diff.setMinimumHeight(190)
        col.addWidget(self.diff, 1)
        self.warning = role_label("", "warning")
        self.warning.hide()
        col.addWidget(self.warning)
        row = QHBoxLayout()
        self.save_btn = QPushButton("Save accepted changes as new version")
        self.save_btn.setObjectName("primary")
        self.save_btn.setEnabled(False)
        self.save_btn.clicked.connect(self.save_version)
        row.addWidget(self.save_btn)
        row.addStretch(1)
        col.addLayout(row)
        self.save_status = QLabel("")
        self.save_status.setObjectName("secondary")
        col.addWidget(self.save_status)
        return card

    def _build_ab(self) -> QWidget:
        box = QGroupBox("3. Compare original and optimized version on identical test cases")
        col = QVBoxLayout(box)
        row = QHBoxLayout()
        left = QFormLayout()
        self.dataset_combo = QComboBox()
        self.judge_combo = QComboBox()
        self.model_list = QListWidget()
        self.model_list.setMaximumHeight(90)
        left.addRow("Dataset", self.dataset_combo)
        left.addRow("Models", self.model_list)
        left.addRow("Evaluator model", self.judge_combo)
        row.addLayout(left, 2)
        self.rules = RuleEditor()
        row.addWidget(self.rules, 2)
        col.addLayout(row)
        buttons = QHBoxLayout()
        self.ab_btn = QPushButton("Run comparison")
        self.ab_btn.setObjectName("primary")
        self.ab_btn.setEnabled(False)
        self.ab_btn.clicked.connect(self.run_ab)
        self.ab_cancel = QPushButton("Cancel")
        self.ab_cancel.setEnabled(False)
        self.ab_cancel.clicked.connect(lambda: self._handle and self._handle.cancel())
        self.open_btn = QPushButton("Open in Experiments")
        self.open_btn.setEnabled(False)
        self.open_btn.clicked.connect(lambda: self.state.navigate.emit("experiments", {"open_experiment": self._ab_experiment}))
        for b in (self.ab_btn, self.ab_cancel, self.open_btn):
            buttons.addWidget(b)
        buttons.addStretch(1)
        col.addLayout(buttons)
        self.ab_progress = ProgressLine()
        self.ab_status = QLabel("Save an optimized version first to enable the comparison.")
        self.ab_status.setObjectName("tertiary")
        self.ab_status.setWordWrap(True)
        col.addWidget(self.ab_progress)
        col.addWidget(self.ab_status)
        self.ab_view, self.ab_model, _ = build_table([
            Column("version", "Version", 150), Column("runs", "Runs", 50, right=True), Column("success", "Success rate", 90, right=True),
            Column("latency", "Avg latency", 90, right=True), Column("tokens", "Tokens", 80, right=True), Column("cost", "Est. cost", 90, right=True),
            Column("rule", "Rule score", 90, right=True), Column("reference", "Reference score", 110, right=True),
            Column("judge", "Judge score (AI)", 120, right=True)], row_height=30)
        self.ab_view.setSortingEnabled(False)
        self.ab_view.setMinimumHeight(110)
        self.ab_view.setMaximumHeight(130)
        col.addWidget(self.ab_view)
        self.ab_note = hint("Both versions run with the same inputs and each model's own settings. Scores are means per method; judge scores are "
                            "AI-generated assessments. Differences on small datasets may be noise.")
        col.addWidget(self.ab_note)
        return box

    # ================= data =================

    def refresh(self) -> None:
        projects = {p.id: p.name for p in self.ctx.projects.list()}
        with QSignalBlocker(self.prompt_combo):
            keep = self.prompt_combo.currentData()
            self.prompt_combo.clear()
            for p in self.ctx.prompts.list_prompts():
                self.prompt_combo.addItem(f"{projects.get(p.project_id, '?')} / {p.title}", p.id)
            self.prompt_combo.setCurrentIndex(max(self.prompt_combo.findData(keep), 0))
        self._load_versions()
        models = self.ctx.models.list_models(enabled_only=True)
        for combo, none_label in ((self.model_combo, None), (self.judge_combo, "None (skip LLM-as-a-judge)")):
            with QSignalBlocker(combo):
                keep = combo.currentData() or (self.ctx.settings.get("evaluator_model_id") if combo is self.judge_combo else None)
                combo.clear()
                if none_label:
                    combo.addItem(none_label, None)
                for m in models:
                    combo.addItem(m.label, m.id)
                combo.setCurrentIndex(max(combo.findData(keep), 0))
        checked = {self.model_list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.model_list.count())
                   if self.model_list.item(i).checkState() == Qt.CheckState.Checked}
        with QSignalBlocker(self.model_list):
            self.model_list.clear()
            for m in models:
                item = QListWidgetItem(m.label)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setData(Qt.ItemDataRole.UserRole, m.id)
                item.setCheckState(Qt.CheckState.Checked if m.id in checked else Qt.CheckState.Unchecked)
                self.model_list.addItem(item)
        with QSignalBlocker(self.dataset_combo):
            keep = self.dataset_combo.currentData()
            self.dataset_combo.clear()
            for d in self.ctx.datasets.list():
                self.dataset_combo.addItem(f"{d.name} ({d.case_count} cases)", d.id)
            self.dataset_combo.setCurrentIndex(max(self.dataset_combo.findData(keep), 0))

    def _on_prompt(self) -> None:
        self._base_version_id = None
        self._new_version_id = None
        self.ab_btn.setEnabled(False)
        self._load_versions()
        self._reset_proposal()

    def _load_versions(self) -> None:
        pid = self.prompt_combo.currentData()
        with QSignalBlocker(self.version_combo):
            keep = self.version_combo.currentData()
            self.version_combo.clear()
            if pid is not None:
                for v in self.ctx.prompts.list_versions(pid):
                    self.version_combo.addItem(f"v{v.version_number}  {one_line(v.note, 40)}", v.id)
            self.version_combo.setCurrentIndex(max(self.version_combo.findData(keep), 0))

    def _reset_proposal(self) -> None:
        self._proposal = None
        self.changes.clear()
        self.diff.clear()
        self.summary.setText("No proposal yet.")
        self.save_btn.setEnabled(False)
        self.warning.hide()

    # ================= analyze and propose =================

    def analyze(self) -> None:
        vid = self.version_combo.currentData()
        if vid is None:
            self.toast("Create a prompt first", "info")
            return
        findings = sorted(self.ctx.optimizer.analyze(vid), key=lambda f: SEVERITY_ORDER[f.severity])
        self.findings.clear()
        if not findings:
            self.findings.addItem("No structural issues found.")
        for f in findings:
            where = f" ({SECTION_LABELS[f.section]})" if f.section else ""
            self.findings.addItem(f"[{f.severity}]{where} {f.message}")

    def propose(self) -> None:
        vid, mid = self.version_combo.currentData(), self.model_combo.currentData()
        if vid is None:
            self.toast("Create a prompt first", "info")
            return
        if mid is None:
            self.toast("Add and select an optimizer model on the Model Registry page", "info")
            return
        objective = self.objective_combo.currentData()
        self._base_version_id = vid
        self._new_version_id = None
        self.ab_btn.setEnabled(False)
        self.analyze()
        self._reset_proposal()
        self.propose_btn.setEnabled(False)
        self.setup_status.setText("Asking the optimizer model...")
        optimizer, prompts = self.ctx.optimizer, self.ctx.prompts

        def job(_c):  # noqa: ANN001
            return prompts.get_version(vid), optimizer.propose(vid, objective, mid)

        def done(result) -> None:  # noqa: ANN001
            version, proposal = result
            self._base_sections = version.sections
            self._proposal = proposal
            self.summary.setText(proposal.summary or "The model proposed the changes below.")
            with QSignalBlocker(self.changes):
                for ch in proposal.changes:
                    item = QListWidgetItem(f"{SECTION_LABELS[ch.section]}: {one_line(ch.rationale, 80) or 'changed'}")
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    item.setCheckState(Qt.CheckState.Checked)
                    self.changes.addItem(item)
            self.changes.setCurrentRow(0)
            self.save_btn.setEnabled(True)
            self.setup_status.setText("Proposal ready. Untick any change you do not want.")
            self._update_warning()

        def failed(message: str) -> None:
            self.setup_status.setText("")
            self.fail(message)

        self.run_bg(job, on_result=done, on_error=failed, on_done=lambda: self.propose_btn.setEnabled(True), label="Optimizing prompt")

    def _checked_changes(self):  # noqa: ANN202
        if not self._proposal:
            return []
        return [ch for i, ch in enumerate(self._proposal.changes) if self.changes.item(i).checkState() == Qt.CheckState.Checked]

    def _show_change(self) -> None:
        row = self.changes.currentRow()
        if not self._proposal or self._base_sections is None or row < 0:
            return
        change = self._proposal.changes[row]
        diffs = self.ctx.prompts.diff_sections(self._base_sections, apply_changes(self._base_sections, [change]), "original", "proposed")
        self.diff.setHtml(diff_html(diffs))

    def _update_warning(self) -> None:
        if not self._proposal or self._base_sections is None:
            return
        removed = removed_variables(self._base_sections, apply_changes(self._base_sections, self._checked_changes()))
        if removed:
            self.warning.setText("These accepted changes remove variables used by the original prompt: " + ", ".join(removed)
                                 + ". Runs would no longer receive those inputs.")
            self.warning.show()
        else:
            self.warning.hide()

    def save_version(self) -> None:
        accepted = self._checked_changes()
        pid, base = self.prompt_combo.currentData(), self._base_version_id or self.version_combo.currentData()
        if not accepted:
            self.toast("Tick at least one change to accept", "info")
            return
        note = prompt(self, "Save optimized version", "Note for the new version:", text=f"Optimizer: {self.objective_combo.currentText()}", ok="Save")
        if note is None:
            return
        try:
            result = self.ctx.optimizer.save_as_new_version(pid, base, accepted, note)
        except PromptLabError as exc:
            self.fail(exc)
            return
        if not result.created:
            self.save_status.setText("The accepted changes did not alter the prompt; no version was created.")
            return
        self._new_version_id = result.version.id
        self.save_status.setText(f"Saved as v{result.version.version_number}. The original version is unchanged.")
        self.ab_status.setText(f"Ready to compare v{self._base_version_number(base)} with v{result.version.version_number}.")
        self.ab_btn.setEnabled(True)
        self.notify("prompts")

    def _base_version_number(self, version_id: int) -> int:
        return self.ctx.prompts.get_version(version_id).version_number

    # ================= A/B comparison =================

    def run_ab(self) -> None:
        if self._handle is not None or self._new_version_id is None:
            return
        pid, base = self.prompt_combo.currentData(), self._base_version_id
        dataset_id = self.dataset_combo.currentData()
        models = [self.model_list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.model_list.count())
                  if self.model_list.item(i).checkState() == Qt.CheckState.Checked]
        try:
            if dataset_id is None:
                raise ValidationFailure("Create a dataset with test cases first (Dataset Manager).")
            if not models:
                raise ValidationFailure("Tick at least one model.")
            evaluation = EvaluationConfig(enabled=True, rules=self.rules.value(), judge_model_id=self.judge_combo.currentData())
            title = self.prompt_combo.currentText().split(" / ", 1)[-1]
            spec = ExperimentSpec(name=f"Optimizer A/B: {title}", prompt_id=pid, version_ids=[base, self._new_version_id],
                                  model_ids=models, dataset_id=dataset_id, evaluation=evaluation, project_id=self.state.current_project_id)
            experiment_id = self.ctx.runner.create(spec)
        except PromptLabError as exc:
            self.ab_status.setText("; ".join(getattr(exc, "issues", [str(exc)])))
            return
        self._ab_experiment = experiment_id
        self.ab_btn.setEnabled(False)
        self.ab_cancel.setEnabled(True)
        runner, analytics = self.ctx.runner, self.ctx.analytics

        def job(c):  # noqa: ANN001
            runner.execute(experiment_id, should_stop=lambda: c.cancelled,
                           on_progress=lambda d, t, m: c.progress(d / max(t, 1), m))
            return analytics.experiment_version_summary(experiment_id)

        def progress(fraction: float, message: str) -> None:
            self.ab_progress.set_value(fraction)
            self.ab_status.setText(message)

        def done() -> None:
            self._handle = None
            self.ab_btn.setEnabled(True)
            self.ab_cancel.setEnabled(False)
            self.ab_progress.set_value(0.0)
            self.open_btn.setEnabled(True)
            if not self.ab_model.rowCount():
                rows = analytics.experiment_version_summary(experiment_id)
                if rows:
                    self._render_ab(rows)
                self.ab_status.setText("Cancelled. Partial results shown." if rows else "Cancelled before any run completed.")
            else:
                self.ab_status.setText("Comparison finished.")
            self.notify("experiments")

        self._handle = self.run_bg(job, on_result=self._render_ab, on_progress=progress, on_done=done, label="Optimizer comparison")

    def _render_ab(self, rows: list[dict]) -> None:
        base_no = self._base_version_number(self._base_version_id) if self._base_version_id else None
        out = []
        for r in rows:
            role = " (original)" if r["version"] == base_no else " (optimized)"
            s = r["scores"]
            out.append({"version": f"v{r['version']}{role}", "runs": r["runs"], "success": fmt_pct(r["successes"] / r["runs"] if r["runs"] else None),
                        "latency": fmt_ms(r["avg_latency_ms"]), "tokens": f"{r['tokens']:,}", "cost": fmt_cost(r["cost_usd"]),
                        "rule": fmt_score(s["rule"]), "reference": fmt_score(s["reference"]), "judge": fmt_score(s["llm_judge"])})
        self.ab_model.set_rows(out)
