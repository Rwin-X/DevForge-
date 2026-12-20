"""Experiment Lab: configure, run, compare and inspect experiments."""

from __future__ import annotations

import json
from datetime import datetime

from pydantic import ValidationError
from PyQt6.QtCore import QSignalBlocker, Qt, QTimer
from PyQt6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QScrollArea,
    QSpinBox, QSplitter, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from ...core.domain.schemas import GenerationParams
from ...core.domain.template import is_reserved_name, sections_variables
from ...core.errors import PromptLabError, ValidationFailure
from ...core.evaluation.schemas import METHOD_LABELS
from ...core.experiments.runner import ExperimentSpec, ManualCase
from ...core.services.evaluation_service import EvaluationConfig
from ...core.services.exports import export_experiment_csv, export_experiment_json
from ..common import Page, fmt_cost, fmt_dt, fmt_ms, fmt_tokens, heading, hint, one_line, role_label
from ..dialogs import confirm
from ..models import Column, build_table
from ..rule_editor import RuleEditor
from ..widgets import Card, EmptyState, ProgressLine

METHOD_SHORT = {"rule": "Rule", "reference": "Reference", "llm_judge": "Judge (AI)"}


def scores_text(evaluations: list) -> str:
    parts = [f"{METHOD_SHORT.get(e.method, e.method)} {e.overall_score:.0f}" for e in evaluations
             if e.status == "ok" and e.overall_score is not None]
    return "   ".join(parts) if parts else "not evaluated"


def format_run_detail(run, evaluations: list, version_number: int | None) -> str:
    lines = [f"Run #{run.id}   prompt v{version_number}   {run.model_label}", f"Started: {fmt_dt(run.started_at)}",
             f"Status: {run.status}" + (f" ({run.error_type})" if run.error_type else "")]
    if run.error_message:
        lines.append(f"Message: {run.error_message}")
    lines.append(f"Settings used: temperature {run.params.get('temperature')}, max output tokens "
                 f"{run.params.get('max_output_tokens')}, timeout {run.params.get('timeout_s')} s")
    lines.append(f"Latency {fmt_ms(run.latency_ms)}   Tokens {fmt_tokens(run.input_tokens, run.output_tokens, run.tokens_estimated)}"
                 f"   Cost {fmt_cost(run.cost_usd)}")
    if evaluations:
        lines += ["", "EVALUATIONS"]
        for ev in evaluations:
            tag = "AI-generated, not an objective measurement" if ev.is_ai_generated else "deterministic"
            score = "n/a" if ev.overall_score is None else f"{ev.overall_score:.1f}/100"
            lines.append(f"[{METHOD_LABELS.get(ev.method, ev.method)}] {score} ({ev.status}; {tag})"
                         + (f"  evaluator: {ev.evaluator_label}" if ev.evaluator_label else ""))
            if ev.error_message:
                lines.append(f"  problem: {ev.error_message}")
            for item in ev.details or []:
                if item.get("assessed"):
                    lines.append(f"  {item['name']}: {item['score']:g} of {item['max']:g}  {item.get('explanation', '')}"
                                 + (f"  [{item['evidence']}]" if item.get("evidence") else ""))
                else:
                    lines.append(f"  {item['name']}: not assessed ({item.get('reason', '')})")
            if ev.limitations:
                lines.append(f"  limitations: {ev.limitations}")
    lines += ["", "INPUT VARIABLES", json.dumps(run.input_variables, ensure_ascii=False, indent=2)]
    if run.expected_output:
        lines += ["", "EXPECTED OUTPUT", run.expected_output]
    lines += ["", "RENDERED PROMPT", run.rendered_prompt or "(not rendered)", "", "RESPONSE", run.response_text or "(none)"]
    return "\n".join(lines)


class ExperimentsPage(Page):
    KEY = "experiments"
    WATCH = ("prompts", "models", "datasets", "experiments", "projects")

    def __init__(self, ctx, state, parent=None) -> None:  # noqa: ANN001
        super().__init__(ctx, state, parent)
        self._handle = None
        self._experiment_id: int | None = None
        self._running_id: int | None = None
        self._data: dict | None = None
        self._reload_timer = QTimer(self)
        self._reload_timer.setSingleShot(True)
        self._reload_timer.timeout.connect(self._reload_results)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        split = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(split)
        split.addWidget(self._build_config())
        split.addWidget(self._build_results())
        split.setSizes([430, 900])
        split.setStretchFactor(1, 1)

    # ================= construction =================

    def _build_config(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setMinimumWidth(400)
        host = QWidget()
        scroll.setWidget(host)
        col = QVBoxLayout(host)
        col.setContentsMargins(16, 14, 10, 14)
        col.setSpacing(10)

        self.name_edit = QLineEdit()
        self.prompt_combo = QComboBox()
        self.prompt_combo.currentIndexChanged.connect(self._on_prompt_changed)
        self.version_list = QListWidget()
        self.version_list.setMaximumHeight(96)
        self.version_list.itemChanged.connect(lambda _i: self._rebuild_manual_columns())
        self.model_list = QListWidget()
        self.model_list.setMaximumHeight(110)
        form = QFormLayout()
        form.setSpacing(6)
        form.addRow("Name", self.name_edit)
        form.addRow("Prompt", self.prompt_combo)
        col.addLayout(form)
        col.addWidget(heading("Prompt versions", secondary=True))
        col.addWidget(self.version_list)
        col.addWidget(heading("Models", secondary=True))
        col.addWidget(self.model_list)

        col.addWidget(heading("Test inputs", secondary=True))
        self.input_tabs = QTabWidget()
        manual = QWidget()
        mcol = QVBoxLayout(manual)
        mcol.setContentsMargins(0, 8, 0, 0)
        self.manual_table = QTableWidget(1, 1)
        self.manual_table.setMinimumHeight(120)
        mrow = QHBoxLayout()
        add_row = QPushButton("Add row")
        del_row = QPushButton("Remove row")
        add_row.clicked.connect(lambda: self.manual_table.insertRow(self.manual_table.rowCount()))
        del_row.clicked.connect(self._remove_manual_row)
        mrow.addWidget(add_row)
        mrow.addWidget(del_row)
        mrow.addStretch(1)
        mcol.addWidget(self.manual_table)
        mcol.addLayout(mrow)
        self.input_tabs.addTab(manual, "Manual")
        data = QWidget()
        dcol = QVBoxLayout(data)
        dcol.setContentsMargins(0, 8, 0, 0)
        self.dataset_combo = QComboBox()
        self.dataset_combo.currentIndexChanged.connect(self._on_dataset_changed)
        self.dataset_info = hint("")
        dcol.addWidget(self.dataset_combo)
        dcol.addWidget(self.dataset_info)
        dcol.addStretch(1)
        self.input_tabs.addTab(data, "Dataset")
        col.addWidget(self.input_tabs)

        box = QGroupBox("Generation")
        bform = QFormLayout(box)
        self.override = QCheckBox("Override each model's default settings")
        self.temperature = QDoubleSpinBox()
        self.temperature.setRange(0.0, 2.0)
        self.temperature.setSingleStep(0.1)
        self.temperature.setValue(0.7)
        self.max_tokens = QSpinBox()
        self.max_tokens.setRange(1, 200_000)
        self.max_tokens.setValue(1024)
        self.timeout = QSpinBox()
        self.timeout.setRange(1, 900)
        self.timeout.setValue(60)
        self.timeout.setSuffix(" s")
        self.repeats = QSpinBox()
        self.repeats.setRange(1, 10)
        self.retries = QSpinBox()
        self.retries.setRange(0, 3)
        for w in (self.temperature, self.max_tokens, self.timeout):
            w.setEnabled(False)
        self.override.toggled.connect(lambda on: [w.setEnabled(on) for w in (self.temperature, self.max_tokens, self.timeout)])
        bform.addRow(self.override)
        bform.addRow("Temperature", self.temperature)
        bform.addRow("Max output tokens", self.max_tokens)
        bform.addRow("Timeout", self.timeout)
        bform.addRow("Repeats per input", self.repeats)
        bform.addRow("Retries on transient errors", self.retries)
        col.addWidget(box)

        ebox = QGroupBox("Evaluation")
        ecol = QVBoxLayout(ebox)
        self.eval_enabled = QCheckBox("Evaluate runs after the experiment")
        self.judge_combo = QComboBox()
        self.rules = RuleEditor()
        ecol.addWidget(self.eval_enabled)
        eform = QFormLayout()
        eform.addRow("Evaluator model", self.judge_combo)
        ecol.addLayout(eform)
        ecol.addWidget(hint("Criteria and their methods are configured on the Evaluation page. Rules below feed the rule-based criteria."))
        ecol.addWidget(self.rules)
        col.addWidget(ebox)

        buttons = QHBoxLayout()
        self.run_btn = QPushButton("Run experiment")
        self.run_btn.setObjectName("primary")
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setEnabled(False)
        self.run_btn.clicked.connect(self.run)
        self.cancel_btn.clicked.connect(self.cancel)
        buttons.addWidget(self.run_btn, 1)
        buttons.addWidget(self.cancel_btn)
        col.addLayout(buttons)
        self.progress = ProgressLine()
        self.run_status = QLabel("")
        self.run_status.setObjectName("tertiary")
        self.run_status.setWordWrap(True)
        self.config_error = role_label("", "danger")
        self.config_error.hide()
        col.addWidget(self.progress)
        col.addWidget(self.run_status)
        col.addWidget(self.config_error)
        col.addStretch(1)
        return scroll

    def _build_results(self) -> QWidget:
        host = QWidget()
        col = QVBoxLayout(host)
        col.setContentsMargins(10, 14, 16, 14)
        col.setSpacing(8)
        top = QHBoxLayout()
        self.history = QComboBox()
        self.history.setMinimumWidth(320)
        self.history.currentIndexChanged.connect(self._on_history_changed)
        self.btn_retry = QPushButton("Retry failed")
        self.btn_csv = QPushButton("Export CSV")
        self.btn_json = QPushButton("Export JSON")
        self.btn_delete = QPushButton("Delete")
        self.btn_delete.setObjectName("danger")
        self.btn_retry.clicked.connect(self.retry_failed)
        self.btn_csv.clicked.connect(lambda: self._export("csv"))
        self.btn_json.clicked.connect(lambda: self._export("json"))
        self.btn_delete.clicked.connect(self.delete_experiment)
        top.addWidget(self.history, 1)
        for b in (self.btn_retry, self.btn_csv, self.btn_json, self.btn_delete):
            top.addWidget(b)
        col.addLayout(top)
        self.summary = QLabel("")
        self.summary.setObjectName("secondary")
        self.summary.setWordWrap(True)
        col.addWidget(self.summary)
        self.empty = EmptyState("flask", "No experiment selected", "Configure an experiment on the left and run it.")
        col.addWidget(self.empty, 1)
        self.result_tabs = QTabWidget()
        col.addWidget(self.result_tabs, 1)
        self.result_tabs.hide()

        sbs = QWidget()
        scol = QVBoxLayout(sbs)
        scol.setContentsMargins(0, 8, 0, 0)
        selector = QHBoxLayout()
        self.input_combo = QComboBox()
        self.input_combo.currentIndexChanged.connect(self._render_cards)
        self.repeat_combo = QComboBox()
        self.repeat_combo.currentIndexChanged.connect(self._render_cards)
        selector.addWidget(QLabel("Input"))
        selector.addWidget(self.input_combo, 1)
        selector.addWidget(QLabel("Repeat"))
        selector.addWidget(self.repeat_combo)
        scol.addLayout(selector)
        self.cards_scroll = QScrollArea()
        self.cards_scroll.setWidgetResizable(True)
        self.cards_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.cards_host = QWidget()
        self.cards_row = QHBoxLayout(self.cards_host)
        self.cards_row.setSpacing(10)
        self.cards_scroll.setWidget(self.cards_host)
        scol.addWidget(self.cards_scroll, 1)
        self.result_tabs.addTab(sbs, "Side by side")

        runs = QSplitter(Qt.Orientation.Vertical)
        self.runs_view, self.runs_model, self.runs_proxy = build_table([
            Column("id", "Run", 50, right=True), Column("version", "Version", 60), Column("model", "Model", 190),
            Column("input", "Input", 190), Column("status", "Status", 80), Column("latency", "Latency", 80, right=True),
            Column("tokens", "Tokens", 80, right=True), Column("cost", "Est. cost", 90, right=True), Column("scores", "Scores")])
        self.runs_view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.runs_view.selectionModel().selectionChanged.connect(self._on_run_selected)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setObjectName("editor")
        runs.addWidget(self.runs_view)
        runs.addWidget(self.detail)
        runs.setSizes([260, 300])
        holder = QWidget()
        hcol = QVBoxLayout(holder)
        hcol.setContentsMargins(0, 8, 0, 0)
        hcol.addWidget(runs)
        self.result_tabs.addTab(holder, "Runs")
        self._set_result_buttons(False)
        return host

    # ================= options =================

    def refresh(self) -> None:
        busy = self._handle is not None
        projects = {p.id: p.name for p in self.ctx.projects.list()}
        with QSignalBlocker(self.prompt_combo):
            keep = self.prompt_combo.currentData()
            self.prompt_combo.clear()
            for p in self.ctx.prompts.list_prompts():
                self.prompt_combo.addItem(f"{projects.get(p.project_id, '?')} / {p.title}", p.id)
            idx = self.prompt_combo.findData(keep)
            self.prompt_combo.setCurrentIndex(max(idx, 0))
        self._load_versions()
        models = self.ctx.models.list_models(enabled_only=True)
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
        with QSignalBlocker(self.judge_combo):
            keep_judge = self.judge_combo.currentData() or self.ctx.settings.get("evaluator_model_id")
            self.judge_combo.clear()
            self.judge_combo.addItem("None (skip LLM-as-a-judge)", None)
            for m in models:
                self.judge_combo.addItem(m.label, m.id)
            self.judge_combo.setCurrentIndex(max(self.judge_combo.findData(keep_judge), 0))
        with QSignalBlocker(self.dataset_combo):
            keep_ds = self.dataset_combo.currentData()
            self.dataset_combo.clear()
            for d in self.ctx.datasets.list():
                self.dataset_combo.addItem(f"{d.name} ({d.case_count} cases)", d.id)
            self.dataset_combo.setCurrentIndex(max(self.dataset_combo.findData(keep_ds), 0))
        self._on_dataset_changed()
        if not self.name_edit.text():
            self.name_edit.setText(f"Experiment {datetime.now():%Y-%m-%d %H:%M}")
        self._reload_history(select=self._experiment_id)
        if busy:
            self.run_btn.setEnabled(False)

    def _load_versions(self) -> None:
        pid = self.prompt_combo.currentData()
        with QSignalBlocker(self.version_list):
            checked = {self.version_list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.version_list.count())
                       if self.version_list.item(i).checkState() == Qt.CheckState.Checked}
            self.version_list.clear()
            if pid is None:
                return
            versions = self.ctx.prompts.list_versions(pid)
            for n, v in enumerate(versions):
                item = QListWidgetItem(f"v{v.version_number}   {one_line(v.note, 50) or '(no note)'}")
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setData(Qt.ItemDataRole.UserRole, v.id)
                on = v.id in checked if checked else n == 0
                item.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
                self.version_list.addItem(item)
        self._rebuild_manual_columns()

    def _on_prompt_changed(self) -> None:
        self.version_list.clear()
        self._load_versions()

    def _checked(self, widget: QListWidget) -> list[int]:
        return [widget.item(i).data(Qt.ItemDataRole.UserRole) for i in range(widget.count())
                if widget.item(i).checkState() == Qt.CheckState.Checked]

    def _selected_variables(self) -> list[str]:
        names: dict[str, None] = {}
        for vid in self._checked(self.version_list):
            try:
                for n in sections_variables(self.ctx.prompts.get_version(vid).sections):
                    if not is_reserved_name(n):
                        names.setdefault(n, None)
            except PromptLabError:
                continue
        return list(names)

    def _rebuild_manual_columns(self) -> None:
        old_headers = [self.manual_table.horizontalHeaderItem(c).text() for c in range(self.manual_table.columnCount())
                       if self.manual_table.horizontalHeaderItem(c)]
        old = {}
        for r in range(self.manual_table.rowCount()):
            for c, h in enumerate(old_headers):
                item = self.manual_table.item(r, c)
                if item and item.text():
                    old[(r, h)] = item.text()
        rows = max(self.manual_table.rowCount(), 1)
        headers = self._selected_variables() + ["Expected output (optional)"]
        self.manual_table.setColumnCount(len(headers))
        self.manual_table.setHorizontalHeaderLabels(headers)
        self.manual_table.setRowCount(rows)
        for r in range(rows):
            for c, h in enumerate(headers):
                self.manual_table.setItem(r, c, QTableWidgetItem(old.get((r, h), "")))
        self.manual_table.horizontalHeader().setStretchLastSection(True)

    def _remove_manual_row(self) -> None:
        row = self.manual_table.currentRow()
        if row >= 0 and self.manual_table.rowCount() > 1:
            self.manual_table.removeRow(row)

    def _on_dataset_changed(self) -> None:
        did = self.dataset_combo.currentData()
        if did is None:
            self.dataset_info.setText("No datasets yet. Create one on the Dataset Manager page.")
            return
        cases = self.ctx.datasets.list_cases(did)
        names = sorted({k for c in cases for k in c.input_variables})
        with_expected = sum(1 for c in cases if c.expected_output)
        self.dataset_info.setText(f"{len(cases)} cases; variables: {', '.join(names) or 'none'}; {with_expected} with expected answers.")

    # ================= running =================

    def _collect_spec(self) -> ExperimentSpec:
        pid = self.prompt_combo.currentData()
        if pid is None:
            raise ValidationFailure("Create a prompt first.")
        versions, models = self._checked(self.version_list), self._checked(self.model_list)
        if not versions:
            raise ValidationFailure("Select at least one prompt version.")
        if not models:
            raise ValidationFailure("Select at least one model. Add one on the Model Registry page if the list is empty.")
        dataset_id, manual = None, []
        if self.input_tabs.currentIndex() == 1:
            dataset_id = self.dataset_combo.currentData()
            if dataset_id is None:
                raise ValidationFailure("Select a dataset or switch to manual inputs.")
            if not self.ctx.datasets.list_cases(dataset_id):
                raise ValidationFailure("The selected dataset has no test cases.")
        else:
            headers = [self.manual_table.horizontalHeaderItem(c).text() for c in range(self.manual_table.columnCount())]
            for r in range(self.manual_table.rowCount()):
                cells = [(self.manual_table.item(r, c).text() if self.manual_table.item(r, c) else "") for c in range(len(headers))]
                if not any(t.strip() for t in cells):
                    continue
                variables = {h: t for h, t in zip(headers[:-1], cells[:-1])}
                empty = [h for h, t in variables.items() if not t.strip()]
                if empty:
                    raise ValidationFailure(f"Row {r + 1} has no value for: {', '.join(empty)}")
                manual.append(ManualCase(variables=variables, expected_output=cells[-1].strip() or None))
            if not manual:
                raise ValidationFailure("Enter at least one manual test input or choose a dataset.")
        params = GenerationParams(temperature=self.temperature.value(), max_output_tokens=self.max_tokens.value(),
                                  timeout_s=self.timeout.value()) if self.override.isChecked() else None
        evaluation = EvaluationConfig(enabled=self.eval_enabled.isChecked(), rules=self.rules.value(),
                                      judge_model_id=self.judge_combo.currentData())
        project = self.state.current_project_id
        try:
            return ExperimentSpec(name=self.name_edit.text().strip() or "Experiment", prompt_id=pid, version_ids=versions,
                                  model_ids=models, dataset_id=dataset_id, manual_cases=manual, repeats=self.repeats.value(),
                                  params_override=params, max_retries=self.retries.value(), evaluation=evaluation,
                                  project_id=project)
        except ValidationError as exc:
            raise ValidationFailure("; ".join(e["msg"] for e in exc.errors())) from None

    def run(self) -> None:
        if self._handle is not None:
            self.toast("An experiment is already running", "info")
            return
        try:
            spec = self._collect_spec()
            total = len(self.ctx.runner.build_plan(spec))
            experiment_id = self.ctx.runner.create(spec)
        except PromptLabError as exc:
            self.config_error.setText("; ".join(getattr(exc, "issues", [str(exc)])))
            self.config_error.show()
            return
        self.config_error.hide()
        self.name_edit.setText("")
        self._experiment_id = experiment_id
        self._start(experiment_id, None, total)

    def retry_failed(self) -> None:
        if self._handle is not None or self._experiment_id is None:
            return
        plan = self.ctx.runner.failed_runs_plan(self._experiment_id)
        if not plan:
            self.toast("There are no failed runs to retry", "info")
            return
        self._start(self._experiment_id, plan, len(plan))

    def _start(self, experiment_id: int, plan, total: int) -> None:  # noqa: ANN001
        runner = self.ctx.runner
        self._running_id = experiment_id
        self.run_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.btn_retry.setEnabled(False)
        self.progress.set_value(0.0)
        self.run_status.setText(f"Starting {total} run(s)...")
        self.state.experiment_state.emit("starting")

        def job(c):  # noqa: ANN001
            return runner.execute(experiment_id, plan, should_stop=lambda: c.cancelled,
                                  on_progress=lambda done, tot, msg: c.progress(done / max(tot, 1), msg))

        self._handle = self.run_bg(job, on_progress=self._on_progress, on_result=self._on_result, on_error=self._on_error,
                                   on_done=self._on_done, label="Experiment")
        self._reload_history(select=experiment_id)

    def cancel(self) -> None:
        if self._handle is not None:
            self._handle.cancel()
            self.run_status.setText("Cancelling after the request in flight completes...")
            self.cancel_btn.setEnabled(False)

    def _on_progress(self, fraction: float, message: str) -> None:
        self.progress.set_value(fraction)
        self.run_status.setText(message)
        self.state.experiment_state.emit(f"{int(fraction * 100)}%")
        if not self._reload_timer.isActive():
            self._reload_timer.start(900)

    def _on_result(self, summary) -> None:  # noqa: ANN001
        text = f"{summary.succeeded} succeeded, {summary.failed} failed"
        if summary.evaluation_judge_failures:
            text += f"; {summary.evaluation_judge_failures} judge evaluation(s) failed"
        self.toast(text, "success" if not summary.failed else "info")

    def _on_error(self, message: str) -> None:
        self.run_status.setText(f"Experiment stopped: {message}")
        self.fail(message)

    def _on_done(self) -> None:
        was_cancelled = False
        if self._running_id is not None:
            try:
                was_cancelled = self.ctx.runner.get_experiment(self._running_id).status in ("cancelled", "running")
            except PromptLabError:
                pass
        self._handle = None
        self.run_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.btn_retry.setEnabled(True)
        self.progress.set_value(0.0)
        self.state.experiment_state.emit("")
        if was_cancelled:
            self.run_status.setText("Cancelled. Completed runs were kept.")
            self.toast("Experiment cancelled; partial results kept", "info")
        else:
            self.run_status.setText("Finished.")
        self.notify("experiments")
        self._reload_history(select=self._running_id)
        self._running_id = None

    # ================= results =================

    def _reload_history(self, select: int | None = None) -> None:
        with QSignalBlocker(self.history):
            self.history.clear()
            for e in self.ctx.runner.list_experiments():
                self.history.addItem(f"#{e.id}  {one_line(e.name, 40)}  [{e.status}]  {fmt_dt(e.created_at)}", e.id)
            idx = self.history.findData(select) if select is not None else -1
            if idx < 0 and self.history.count():
                idx = 0 if self._experiment_id is None else max(self.history.findData(self._experiment_id), 0)
            self.history.setCurrentIndex(idx)
        eid = self.history.currentData()
        if eid is None:
            self._experiment_id = None
            self.empty.show()
            self.result_tabs.hide()
            self.summary.setText("")
            self._set_result_buttons(False)
        elif eid != self._experiment_id or select is not None:
            self._experiment_id = eid
            self._reload_results()

    def _on_history_changed(self) -> None:
        eid = self.history.currentData()
        if eid is not None and eid != self._experiment_id:
            self._experiment_id = eid
            self._reload_results()

    def _set_result_buttons(self, on: bool) -> None:
        for b in (self.btn_retry, self.btn_csv, self.btn_json, self.btn_delete):
            b.setEnabled(on)

    def _reload_results(self) -> None:
        eid = self._experiment_id
        if eid is None:
            return
        runner, evaluation, prompts = self.ctx.runner, self.ctx.evaluation, self.ctx.prompts

        def job(_c):  # noqa: ANN001
            experiment = runner.get_experiment(eid)
            runs = runner.list_runs(eid)
            evals = {r.id: evaluation.list_evaluations(r.id) for r in runs}
            versions = {v.id: v.version_number for v in prompts.list_versions(experiment.prompt_id)}
            return {"experiment": experiment, "runs": runs, "evals": evals, "versions": versions}

        def done(data) -> None:  # noqa: ANN001
            if data["experiment"].id == self._experiment_id:
                self._render(data)

        self.run_bg(job, on_result=done, label="Loading results")

    def _render(self, data: dict) -> None:
        self._data = data
        experiment, runs = data["experiment"], data["runs"]
        self.empty.hide()
        self.result_tabs.show()
        self._set_result_buttons(self._handle is None)
        ok = sum(1 for r in runs if r.status == "success")
        demo = "   [DEMO DATA]" if experiment.is_demo else ""
        self.summary.setText(f"{experiment.name}{demo}   status: {experiment.status}   {len(runs)} runs ({ok} succeeded, {len(runs) - ok} failed)")
        evals, versions = data["evals"], data["versions"]
        self.runs_model.set_rows([{
            "id": r.id, "version": f"v{versions.get(r.prompt_version_id, '?')}", "model": r.model_label.split(" (")[0],
            "input": one_line(" | ".join(str(v) for v in (r.input_variables or {}).values()), 40),
            "status": r.status + (" *" if r.error_type == "truncated" else ""), "latency": fmt_ms(r.latency_ms),
            "tokens": fmt_tokens(r.input_tokens, r.output_tokens, r.tokens_estimated), "cost": fmt_cost(r.cost_usd),
            "scores": scores_text(evals.get(r.id, []))} for r in runs])
        keys: dict[str, str] = {}
        for r in runs:
            key = json.dumps(r.input_variables, sort_keys=True, ensure_ascii=False)
            keys.setdefault(key, one_line(" | ".join(str(v) for v in (r.input_variables or {}).values()), 70))
        with QSignalBlocker(self.input_combo):
            keep = self.input_combo.currentData()
            self.input_combo.clear()
            for n, (key, label) in enumerate(keys.items(), start=1):
                self.input_combo.addItem(f"{n}. {label}", key)
            self.input_combo.setCurrentIndex(max(self.input_combo.findData(keep), 0))
        repeats = sorted({r.repeat_index for r in runs})
        with QSignalBlocker(self.repeat_combo):
            keep_r = self.repeat_combo.currentData()
            self.repeat_combo.clear()
            for rep in repeats:
                self.repeat_combo.addItem(str(rep + 1), rep)
            self.repeat_combo.setCurrentIndex(max(self.repeat_combo.findData(keep_r), 0))
        self._render_cards()

    def _render_cards(self) -> None:
        while self.cards_row.count():
            item = self.cards_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not self._data:
            return
        key, rep = self.input_combo.currentData(), self.repeat_combo.currentData() or 0
        latest: dict[tuple[int, str], object] = {}
        for r in sorted(self._data["runs"], key=lambda x: x.id):  # later runs (retries) supersede earlier ones
            if r.repeat_index == rep and json.dumps(r.input_variables, sort_keys=True, ensure_ascii=False) == key:
                latest[(r.prompt_version_id, r.model_label)] = r
        versions = self._data["versions"]
        unique = sorted(latest.values(), key=lambda x: (versions.get(x.prompt_version_id, 0), x.model_label))
        for run in unique:
            self.cards_row.addWidget(self._make_card(run))
        self.cards_row.addStretch(1)

    def _make_card(self, run) -> QWidget:  # noqa: ANN001
        card = Card()
        card.setMinimumWidth(300)
        card.setMaximumWidth(420)
        col = card.layout()
        version = self._data["versions"].get(run.prompt_version_id, "?")
        col.addWidget(heading(f"v{version}   {run.model_label.split(' (')[0]}", secondary=True))
        meta = QLabel(f"{fmt_ms(run.latency_ms)}   {fmt_tokens(run.input_tokens, run.output_tokens, run.tokens_estimated)} tokens   {fmt_cost(run.cost_usd)}")
        meta.setObjectName("tertiary")
        col.addWidget(meta)
        evals = self._data["evals"].get(run.id, [])
        col.addWidget(role_label(scores_text(evals), "info"))
        if run.status != "success":
            col.addWidget(role_label(f"{run.status}: {run.error_message or run.error_type}", "danger"))
        elif run.error_type == "truncated":
            col.addWidget(role_label("Output was cut off at the maximum output tokens.", "warning"))
        text = QPlainTextEdit(run.response_text if run.status == "success" else "")
        text.setReadOnly(True)
        text.setObjectName("editor")
        text.setMinimumHeight(220)
        col.addWidget(text, 1)
        return card

    def _on_run_selected(self) -> None:
        rows = self.runs_view.selectionModel().selectedRows()
        if not rows or not self._data:
            return
        row = self.runs_model.row_at(self.runs_proxy.mapToSource(rows[0]).row())
        run = next((r for r in self._data["runs"] if r.id == row["id"]), None)
        if run:
            self.detail.setPlainText(format_run_detail(run, self._data["evals"].get(run.id, []),
                                                       self._data["versions"].get(run.prompt_version_id)))

    # ================= export and delete =================

    def _export(self, kind: str) -> None:
        if self._experiment_id is None:
            return
        default = str(self.ctx.paths.export_dir / f"experiment-{self._experiment_id}.{kind}")
        path, _ = QFileDialog.getSaveFileName(self, "Export experiment", default, f"{kind.upper()} files (*.{kind})")
        if not path:
            return
        eid = self._experiment_id
        func = export_experiment_csv if kind == "csv" else export_experiment_json
        self.run_bg(lambda _c: func(self.ctx, eid, path), on_result=lambda n: self.toast(f"Exported {n} runs", "success"),
                    label="Exporting")

    def delete_experiment(self) -> None:
        if self._experiment_id is None or self._handle is not None:
            return
        if confirm(self, "Delete experiment", "Permanently delete this experiment with all of its runs and evaluations?",
                   ok="Delete", danger=True):
            try:
                self.ctx.runner.delete_experiment(self._experiment_id)
            except PromptLabError as exc:
                self.fail(exc)
                return
            self._experiment_id = None
            self._data = None
            self.notify("experiments")
            self._reload_history()

    def handle_payload(self, payload: dict) -> None:
        if payload.get("run"):
            self.run()
        if payload.get("open_experiment"):
            self._experiment_id = int(payload["open_experiment"])
            self._reload_history(select=self._experiment_id)
