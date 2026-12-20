"""Evaluation: criteria configuration and evaluation of stored experiment runs."""

from __future__ import annotations

from PyQt6.QtCore import QSignalBlocker, Qt
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPlainTextEdit,
    QPushButton, QSplitter, QTabWidget, QVBoxLayout, QWidget,
)

from ...core.errors import PromptLabError, ValidationFailure
from ...core.evaluation import reference as ref_engine
from ...core.evaluation import rules as rule_engine
from ...core.evaluation.schemas import METHOD_LABELS
from ...core.services.evaluation_service import EvaluationConfig
from ..common import Page, fmt_score, heading, hint, one_line, role_label
from ..dialogs import confirm, prompt
from ..models import Column, build_table
from ..rule_editor import RuleEditor
from ..widgets import Card, ProgressLine
from .experiments import format_run_detail

DISCLOSURE = ("LLM-as-a-judge scores are AI-generated assessments. They are opinions of a language model, can be wrong or biased, and are "
              "never objective measurements. Rule-based scores are deterministic but only measure what the rules encode. Reference-based "
              "scores measure word overlap with an expected answer, not meaning.")


def allowed_methods(key: str, builtin: bool) -> list[str]:
    if not builtin:
        return ["llm_judge"]
    methods = []
    if key in rule_engine.SUPPORTED:
        methods.append("rule")
    if key in ref_engine.SUPPORTED:
        methods.append("reference")
    methods.append("llm_judge")
    return methods


class EvaluationPage(Page):
    KEY = "evaluation"
    WATCH = ("experiments", "models", "criteria")

    def __init__(self, ctx, state, parent=None) -> None:  # noqa: ANN001
        super().__init__(ctx, state, parent)
        self._criterion_id: int | None = None
        self._handle = None
        self._data: dict | None = None
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 14, 20, 14)
        root.setSpacing(8)
        root.addWidget(role_label(DISCLOSURE, "warning"))
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self.tabs.addTab(self._build_criteria(), "Criteria")
        self.tabs.addTab(self._build_runner(), "Evaluate an experiment")

    # ================= criteria tab =================

    def _build_criteria(self) -> QWidget:
        host = QWidget()
        row = QHBoxLayout(host)
        row.setContentsMargins(0, 10, 0, 0)
        left = QVBoxLayout()
        self.crit_list = QListWidget()
        self.crit_list.currentItemChanged.connect(self._on_criterion)
        add = QPushButton("Add custom criterion")
        add.clicked.connect(self.add_custom)
        self.btn_del = QPushButton("Delete custom criterion")
        self.btn_del.setObjectName("danger")
        self.btn_del.clicked.connect(self.delete_custom)
        left.addWidget(self.crit_list, 1)
        left.addWidget(add)
        left.addWidget(self.btn_del)
        row.addLayout(left, 2)

        card = Card()
        col = card.layout()
        self.crit_title = heading("Criterion")
        col.addWidget(self.crit_title)
        form = QFormLayout()
        self.crit_description = QPlainTextEdit()
        self.crit_description.setMaximumHeight(90)
        self.crit_weight = QDoubleSpinBox()
        self.crit_weight.setRange(0.0, 100.0)
        self.crit_weight.setSingleStep(0.5)
        self.crit_min = QDoubleSpinBox()
        self.crit_min.setRange(-1000, 1000)
        self.crit_max = QDoubleSpinBox()
        self.crit_max.setRange(-1000, 1000)
        self.crit_method = QComboBox()
        self.crit_enabled = QCheckBox("Enabled")
        form.addRow("Description", self.crit_description)
        form.addRow("Weight", self.crit_weight)
        form.addRow("Score minimum", self.crit_min)
        form.addRow("Score maximum", self.crit_max)
        form.addRow("Method", self.crit_method)
        form.addRow("", self.crit_enabled)
        col.addLayout(form)
        self.crit_hint = hint("")
        col.addWidget(self.crit_hint)
        self.crit_error = role_label("", "danger")
        self.crit_error.hide()
        col.addWidget(self.crit_error)
        save = QPushButton("Save criterion")
        save.setObjectName("primary")
        save.clicked.connect(self.save_criterion)
        col.addWidget(save, 0, Qt.AlignmentFlag.AlignLeft)
        col.addWidget(hint("Overall scores are the weighted mean of normalized criterion scores (0-100). Criteria that cannot be assessed "
                           "are excluded from the mean and reported as not assessed; they never count as zero."))
        col.addStretch(1)
        row.addWidget(card, 3)
        return host

    def _load_criteria(self) -> None:
        with QSignalBlocker(self.crit_list):
            self.crit_list.clear()
            for c in self.ctx.evaluation.list_criteria():
                item = QListWidgetItem(f"{c.name}   [{METHOD_LABELS.get(c.method, c.method)}]" + ("" if c.enabled else "   (disabled)"))
                item.setData(Qt.ItemDataRole.UserRole, c)
                self.crit_list.addItem(item)
                if c.id == self._criterion_id:
                    self.crit_list.setCurrentItem(item)
        if self.crit_list.currentItem() is None and self.crit_list.count():
            self.crit_list.setCurrentRow(0)
        else:
            self._on_criterion(self.crit_list.currentItem())

    def _on_criterion(self, item: QListWidgetItem | None) -> None:
        if item is None:
            return
        c = item.data(Qt.ItemDataRole.UserRole)
        self._criterion_id = c.id
        self.crit_title.setText(c.name + ("" if c.is_builtin else "   (custom)"))
        self.crit_description.setPlainText(c.description)
        self.crit_weight.setValue(c.weight)
        self.crit_min.setValue(c.min_score)
        self.crit_max.setValue(c.max_score)
        self.crit_enabled.setChecked(c.enabled)
        with QSignalBlocker(self.crit_method):
            self.crit_method.clear()
            for m in allowed_methods(c.key, c.is_builtin):
                self.crit_method.addItem(METHOD_LABELS[m], m)
            self.crit_method.setCurrentIndex(max(self.crit_method.findData(c.method), 0))
        self.crit_hint.setText("Methods offered are the ones that can actually measure this criterion. "
                               + ("Custom criteria are scored by an evaluator model." if not c.is_builtin else ""))
        self.btn_del.setEnabled(not c.is_builtin)
        self.crit_error.hide()

    def save_criterion(self) -> None:
        if self._criterion_id is None:
            return
        try:
            self.ctx.evaluation.update_criterion(
                self._criterion_id, description=self.crit_description.toPlainText(), weight=self.crit_weight.value(),
                min_score=self.crit_min.value(), max_score=self.crit_max.value(), method=self.crit_method.currentData(),
                enabled=self.crit_enabled.isChecked())
        except ValidationFailure as exc:
            self.crit_error.setText("; ".join(exc.issues))
            self.crit_error.show()
            return
        self.crit_error.hide()
        self.toast("Criterion saved", "success")
        self.notify("criteria")

    def add_custom(self) -> None:
        name = prompt(self, "Add criterion", "Criterion name (scored by an evaluator model):", ok="Add")
        if not name:
            return
        try:
            row = self.ctx.evaluation.create_criterion(name, "Describe exactly what a high score means.")
        except PromptLabError as exc:
            self.fail(exc)
            return
        self._criterion_id = row.id
        self.notify("criteria")

    def delete_custom(self) -> None:
        if self._criterion_id is None:
            return
        if confirm(self, "Delete criterion", "Delete this custom criterion? Stored evaluation results keep their recorded scores.", ok="Delete", danger=True):
            try:
                self.ctx.evaluation.delete_criterion(self._criterion_id)
            except PromptLabError as exc:
                self.fail(exc)
                return
            self._criterion_id = None
            self.notify("criteria")

    # ================= evaluate tab =================

    def _build_runner(self) -> QWidget:
        host = QWidget()
        col = QVBoxLayout(host)
        col.setContentsMargins(0, 10, 0, 0)
        top = QHBoxLayout()
        self.exp_combo = QComboBox()
        self.exp_combo.setMinimumWidth(320)
        self.exp_combo.currentIndexChanged.connect(self._on_experiment)
        self.judge_combo = QComboBox()
        self.run_btn = QPushButton("Run evaluation")
        self.run_btn.setObjectName("primary")
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setEnabled(False)
        self.run_btn.clicked.connect(self.run_evaluation)
        self.cancel_btn.clicked.connect(lambda: self._handle and self._handle.cancel())
        top.addWidget(QLabel("Experiment"))
        top.addWidget(self.exp_combo, 1)
        top.addWidget(QLabel("Evaluator model"))
        top.addWidget(self.judge_combo, 1)
        top.addWidget(self.run_btn)
        top.addWidget(self.cancel_btn)
        col.addLayout(top)
        self.progress = ProgressLine()
        self.status = QLabel("")
        self.status.setObjectName("tertiary")
        col.addWidget(self.progress)
        col.addWidget(self.status)
        split = QSplitter(Qt.Orientation.Horizontal)
        rules_card = Card()
        rules_card.layout().addWidget(heading("Rules for rule-based criteria", secondary=True))
        self.rules = RuleEditor()
        rules_card.layout().addWidget(self.rules)
        rules_card.layout().addStretch(1)
        rules_card.setMinimumWidth(300)
        rules_card.setMaximumWidth(380)
        split.addWidget(rules_card)
        results = QSplitter(Qt.Orientation.Vertical)
        self.view, self.model, self.proxy = build_table([
            Column("run", "Run", 50, right=True), Column("model", "Model", 170), Column("input", "Input", 200),
            Column("method", "Method", 120), Column("status", "Status", 100), Column("score", "Score (0-100)", 100, right=True),
            Column("source", "Source", 150)])
        self.view.selectionModel().selectionChanged.connect(self._on_row)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setObjectName("editor")
        results.addWidget(self.view)
        results.addWidget(self.detail)
        results.setSizes([260, 300])
        split.addWidget(results)
        split.setStretchFactor(1, 1)
        col.addWidget(split, 1)
        return host

    def refresh(self) -> None:
        self._load_criteria()
        models = self.ctx.models.list_models(enabled_only=True)
        with QSignalBlocker(self.judge_combo):
            keep = self.judge_combo.currentData() or self.ctx.settings.get("evaluator_model_id")
            self.judge_combo.clear()
            self.judge_combo.addItem("None (skip LLM-as-a-judge)", None)
            for m in models:
                self.judge_combo.addItem(m.label, m.id)
            self.judge_combo.setCurrentIndex(max(self.judge_combo.findData(keep), 0))
        with QSignalBlocker(self.exp_combo):
            keep_e = self.exp_combo.currentData()
            self.exp_combo.clear()
            for e in self.ctx.runner.list_experiments():
                self.exp_combo.addItem(f"#{e.id}  {one_line(e.name, 40)}  [{e.status}]", e.id)
            self.exp_combo.setCurrentIndex(max(self.exp_combo.findData(keep_e), 0))
        self._on_experiment()

    def _on_experiment(self) -> None:
        eid = self.exp_combo.currentData()
        if eid is None:
            self.model.set_rows([])
            self.detail.clear()
            return
        try:
            spec = self.ctx.runner.load_spec(eid)
            self.rules.set_value(spec.evaluation.rules)
        except PromptLabError:
            pass
        self._load_results(eid)

    def _load_results(self, eid: int) -> None:
        runner, evaluation, prompts = self.ctx.runner, self.ctx.evaluation, self.ctx.prompts

        def job(_c):  # noqa: ANN001
            experiment = runner.get_experiment(eid)
            runs = runner.list_runs(eid)
            versions = {v.id: v.version_number for v in prompts.list_versions(experiment.prompt_id)}
            return {"eid": eid, "runs": {r.id: r for r in runs}, "versions": versions,
                    "evals": {r.id: evaluation.list_evaluations(r.id) for r in runs}}

        def done(data) -> None:  # noqa: ANN001
            if data["eid"] == self.exp_combo.currentData():
                self._render(data)

        self.run_bg(job, on_result=done, label="Loading evaluations")

    def _render(self, data: dict) -> None:
        self._data = data
        rows = []
        for run_id, evs in data["evals"].items():
            run = data["runs"][run_id]
            for ev in evs:
                rows.append({"run": run_id, "model": run.model_label.split(" (")[0],
                             "input": one_line(" | ".join(str(v) for v in (run.input_variables or {}).values()), 40),
                             "method": METHOD_LABELS.get(ev.method, ev.method), "status": ev.status,
                             "score": fmt_score(ev.overall_score),
                             "source": "AI-generated" if ev.is_ai_generated else "deterministic", "_run": run_id})
        self.model.set_rows(rows)
        if not rows:
            self.detail.setPlainText("No evaluations stored for this experiment yet. Choose an evaluator model if you want LLM-as-a-judge, "
                                     "set rules if you want rule-based checks, then click Run evaluation.")

    def _on_row(self) -> None:
        rows = self.view.selectionModel().selectedRows()
        if not rows or not self._data:
            return
        run_id = self.model.row_at(self.proxy.mapToSource(rows[0]).row())["_run"]
        run = self._data["runs"][run_id]
        self.detail.setPlainText(format_run_detail(run, self._data["evals"].get(run_id, []), self._data["versions"].get(run.prompt_version_id)))

    def run_evaluation(self) -> None:
        eid = self.exp_combo.currentData()
        if eid is None or self._handle is not None:
            return
        config = EvaluationConfig(enabled=True, rules=self.rules.value(), judge_model_id=self.judge_combo.currentData())
        run_ids = [r.id for r in self.ctx.runner.list_runs(eid) if r.status == "success"]
        if not run_ids:
            self.toast("This experiment has no successful runs to evaluate", "info")
            return
        self.run_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        evaluation = self.ctx.evaluation

        def job(c):  # noqa: ANN001
            return evaluation.evaluate_runs(run_ids, config, should_stop=lambda: c.cancelled,
                                            on_progress=lambda done, total: c.progress(done / max(total, 1), f"Evaluated {done} of {total}"))

        def result(summary) -> None:  # noqa: ANN001
            text = f"Evaluated {summary.evaluated_runs} run(s)"
            if summary.judge_failures:
                text += f"; {summary.judge_failures} judge evaluation(s) failed or returned invalid output"
            self.toast(text, "info" if summary.judge_failures else "success")

        def progress(fraction: float, message: str) -> None:
            self.progress.set_value(fraction)
            self.status.setText(message)

        def done() -> None:
            self._handle = None
            self.run_btn.setEnabled(True)
            self.cancel_btn.setEnabled(False)
            self.progress.set_value(0.0)
            self.status.setText("")
            self._load_results(eid)
            self.notify("experiments")

        self._handle = self.run_bg(job, on_result=result, on_progress=progress, on_done=done, label="Evaluating")
