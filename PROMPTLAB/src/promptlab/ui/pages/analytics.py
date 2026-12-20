"""Analytics: performance and quality metrics computed from stored runs and evaluations."""

from __future__ import annotations

from datetime import timedelta

from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QTabWidget, QVBoxLayout, QWidget,
)

from ...core.database.models import utcnow
from ...core.evaluation.schemas import METHOD_LABELS
from .. import theme
from ..charts import BarChart, LineChart, day_labels
from ..common import Page, fmt_cost, fmt_dt, fmt_ms, fmt_pct, fmt_score, hint, one_line, role_label
from ..models import Column, build_table
from ..widgets import Card, StatTile


class AnalyticsPage(Page):
    KEY = "analytics"
    WATCH = ("experiments", "models", "prompts", "criteria")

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

        filters = QHBoxLayout()
        self.method = QComboBox()
        self.method.addItem("All evaluation methods", None)
        for key, label in METHOD_LABELS.items():
            self.method.addItem(label, key)
        self.period = QComboBox()
        for label, days in (("All time", None), ("Last 7 days", 7), ("Last 30 days", 30)):
            self.period.addItem(label, days)
        self.shared = QCheckBox("Compare models on shared inputs only")
        self.shared.setChecked(True)
        reload_btn = QPushButton("Refresh")
        for w in (self.method, self.period):
            w.currentIndexChanged.connect(self.refresh)
        self.shared.toggled.connect(self.refresh)
        reload_btn.clicked.connect(self.refresh)
        filters.addWidget(QLabel("Scores"))
        filters.addWidget(self.method)
        filters.addWidget(self.period)
        filters.addWidget(self.shared)
        filters.addStretch(1)
        filters.addWidget(reload_btn)
        col.addLayout(filters)

        tiles = QGridLayout()
        tiles.setSpacing(10)
        self.tile_runs = StatTile("Executions")
        self.tile_success = StatTile("Success rate")
        self.tile_error = StatTile("Error rate")
        self.tile_latency = StatTile("Average latency")
        self.tile_score = StatTile("Average evaluation score")
        self.tile_tokens = StatTile("Token consumption")
        self.tile_cost = StatTile("Estimated cost")
        for i, t in enumerate((self.tile_runs, self.tile_success, self.tile_error, self.tile_latency, self.tile_score, self.tile_tokens, self.tile_cost)):
            tiles.addWidget(t, 0, i)
            tiles.setColumnStretch(i, 1)
        col.addLayout(tiles)

        self.notes = role_label("", "info")
        self.notes.hide()
        col.addWidget(self.notes)

        grid = QGridLayout()
        grid.setSpacing(12)
        self.c_latency = BarChart("Average latency by model (ms)")
        self.c_score = BarChart("Average evaluation score by model (0-100)")
        self.c_runs = LineChart("Runs per day, last 30 days")
        self.c_cost = LineChart("Estimated cost per day (USD), last 30 days")
        for i, chart in enumerate((self.c_latency, self.c_score, self.c_runs, self.c_cost)):
            card = Card()
            card.layout().addWidget(chart)
            grid.addWidget(card, i // 2, i % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        col.addLayout(grid)

        tabs = QTabWidget()
        tabs.setMinimumHeight(300)
        self.model_view, self.model_model, _ = build_table([
            Column("rank", "#", 36, right=True), Column("model", "Model", 190), Column("runs", "Runs", 55, right=True),
            Column("success", "Success", 75, right=True), Column("errors", "Errors", 60, right=True), Column("latency", "Avg latency", 90, right=True),
            Column("tokens", "Tokens", 100, right=True), Column("cost", "Est. cost", 90, right=True), Column("score", "Avg score", 80, right=True),
            Column("config", "Settings used", 220)])
        self.version_view, self.version_model, _ = build_table([
            Column("rank", "#", 36, right=True), Column("prompt", "Prompt", 220), Column("version", "Version", 70), Column("runs", "Runs", 55, right=True),
            Column("success", "Success", 75, right=True), Column("latency", "Avg latency", 90, right=True), Column("tokens", "Tokens", 90, right=True),
            Column("score", "Avg score", 80, right=True)])
        self.history_view, self.history_model, _ = build_table([
            Column("id", "#", 40, right=True), Column("name", "Experiment", 280), Column("status", "Status", 90), Column("created", "Created", 130),
            Column("runs", "Runs", 55, right=True), Column("errors", "Errors", 60, right=True), Column("score", "Avg score", 80, right=True)])
        for view, title in ((self.model_view, "Model ranking"), (self.version_view, "Prompt version ranking"), (self.history_view, "Experiment history")):
            tabs.addTab(view, title)
        col.addWidget(tabs)
        self.footnote = hint("")
        col.addWidget(self.footnote)
        col.addStretch(1)

    def refresh(self) -> None:
        method, days = self.method.currentData(), self.period.currentData()
        shared = self.shared.isChecked()
        since = utcnow() - timedelta(days=days) if days else None
        a = self.ctx.analytics

        def job(_c):  # noqa: ANN001
            return {"ov": a.overview(since), "cmp": a.model_comparison(comparable_only=shared, method=method, since=since),
                    "versions": a.version_ranking(method=method), "history": a.experiment_history(method=method),
                    "score": a.average_score(method=method, since=since), "activity": a.daily_activity(30), "cost": a.daily_cost(30)}

        self.run_bg(job, on_result=self._render, label="Computing analytics")

    def _render(self, d: dict) -> None:
        ov, cmp = d["ov"], d["cmp"]
        self.tile_runs.set_value(f"{ov.requests:,}")
        self.tile_success.set_value(fmt_pct(ov.success_rate))
        self.tile_error.set_value(fmt_pct(None if ov.success_rate is None else 1 - ov.success_rate))
        self.tile_latency.set_value(fmt_ms(ov.avg_latency_ms))
        score, n = d["score"]
        self.tile_score.set_value(fmt_score(score))
        self.tile_score.setToolTip(f"Mean over {n} evaluated run(s)." if n else "No evaluations stored yet.")
        self.tile_tokens.set_value(f"{ov.total_tokens:,}")
        self.tile_tokens.setToolTip("Sum of reported token counts; counts marked '~' in tables are estimates.")
        self.tile_cost.set_value(fmt_cost(ov.total_cost_usd))
        notes = list(cmp.notes)
        if cmp.comparable_only and cmp.shared_inputs:
            notes.insert(0, f"Model comparison uses {cmp.shared_inputs} shared input(s) (same prompt version and variables run by two or more models).")
        self.notes.setText("\n".join(notes))
        self.notes.setVisible(bool(notes))

        rows = cmp.rows
        self.c_latency.set_data([m.label.split(" (")[0] for m in rows if m.avg_latency_ms is not None],
                                [m.avg_latency_ms for m in rows if m.avg_latency_ms is not None], empty_message="No successful runs")
        scored = [m for m in rows if m.avg_score is not None]
        self.c_score.set_data([m.label.split(" (")[0] for m in scored], [m.avg_score for m in scored], y_max=100, color=theme.ACCENT_2,
                              empty_message="No evaluations for this selection")
        days = d["activity"]
        self.c_runs.set_series(day_labels([x[0] for x in days]), [("runs", [x[1] for x in days], theme.ACCENT)], empty_message="No runs in the last 30 days")
        costs = d["cost"]
        self.c_cost.set_series(day_labels([x[0] for x in costs]), [("cost", [x[1] for x in costs], theme.ACCENT_2)],
                               empty_message="No cost data (configure model prices)")

        self.model_model.set_rows([{
            "rank": i, "model": m.label, "runs": m.runs, "success": fmt_pct(m.success_rate), "errors": m.errors,
            "latency": fmt_ms(m.avg_latency_ms),
            "tokens": f"{'~' if m.tokens_estimated else ''}{m.input_tokens + m.output_tokens:,}",
            "cost": fmt_cost(m.cost_usd) + (f" (+{m.runs_without_cost} unpriced)" if m.runs_without_cost and m.cost_usd is not None else ""),
            "score": fmt_score(m.avg_score), "config": "; ".join(m.configs)} for i, m in enumerate(rows, start=1)])
        self.version_model.set_rows([{
            "rank": i, "prompt": one_line(v.prompt_title, 40), "version": f"v{v.version_number}", "runs": v.runs,
            "success": fmt_pct(v.successes / v.runs if v.runs else None), "latency": fmt_ms(v.avg_latency_ms),
            "tokens": f"{v.tokens:,}", "score": fmt_score(v.avg_score)} for i, v in enumerate(d["versions"], start=1)])
        self.history_model.set_rows([{
            "id": e.id, "name": one_line(e.name, 50) + (" [demo]" if e.is_demo else ""), "status": e.status, "created": fmt_dt(e.created_at),
            "runs": e.runs, "errors": e.errors, "score": fmt_score(e.avg_score)} for e in d["history"]])
        self.footnote.setText("Rankings sort by average evaluation score, then name. Costs are estimates from the prices configured per model. "
                              "Average scores combine methods unless one is selected; AI-judge scores are opinions, not measurements.")
