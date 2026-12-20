"""Dashboard: overview of stored data only."""

from __future__ import annotations

from PyQt6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from ...core import demo
from .. import theme
from ..charts import BarChart, LineChart, day_labels
from ..common import Page, fmt_cost, fmt_dt, fmt_ms, fmt_score, hint, one_line
from ..dialogs import confirm
from ..models import Column, build_table
from ..widgets import Card, StatTile


def _short_model(label: str) -> str:
    return label.split(" (")[0]


class DashboardPage(Page):
    KEY = "dashboard"
    WATCH = ("prompts", "models", "experiments", "datasets", "projects", "criteria")

    def __init__(self, ctx, state, parent=None) -> None:  # noqa: ANN001
        super().__init__(ctx, state, parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)
        content = QWidget()
        scroll.setWidget(content)
        col = QVBoxLayout(content)
        col.setContentsMargins(20, 16, 20, 20)
        col.setSpacing(14)

        self.banner = Card()
        self.banner_text = QLabel("")
        self.banner_text.setWordWrap(True)
        self.banner_button = QPushButton("")
        self.banner_secondary = QPushButton("")
        row = QHBoxLayout()
        row.addWidget(self.banner_text, 1)
        row.addWidget(self.banner_secondary)
        row.addWidget(self.banner_button)
        self.banner.layout().addLayout(row)
        col.addWidget(self.banner)

        tiles = QGridLayout()
        tiles.setSpacing(10)
        self.t_prompts = StatTile("Prompts")
        self.t_experiments = StatTile("Experiments")
        self.t_models = StatTile("Models (enabled / total)")
        self.t_requests = StatTile("API requests")
        self.t_latency = StatTile("Average latency")
        self.t_cost = StatTile("Estimated API cost")
        for i, tile in enumerate((self.t_prompts, self.t_experiments, self.t_models, self.t_requests, self.t_latency, self.t_cost)):
            tiles.addWidget(tile, 0, i)
            tiles.setColumnStretch(i, 1)
        col.addLayout(tiles)

        charts = QGridLayout()
        charts.setSpacing(12)
        self.c_activity = BarChart("Runs per day, last 30 days")
        self.c_usage = BarChart("Model usage (runs)")
        self.c_scores = BarChart("Average evaluation score by criterion (0-100)")
        self.c_cost = LineChart("Estimated cost per day (USD)")
        for i, chart in enumerate((self.c_activity, self.c_usage, self.c_scores, self.c_cost)):
            card = Card()
            card.layout().addWidget(chart)
            charts.addWidget(card, i // 2, i % 2)
        charts.setColumnStretch(0, 1)
        charts.setColumnStretch(1, 1)
        col.addLayout(charts)

        lists = QHBoxLayout()
        lists.setSpacing(12)
        self.recent_view, self.recent_model, _ = build_table([
            Column("name", "Recent experiments", 190), Column("status", "Status", 80),
            Column("runs", "Runs", 50, right=True), Column("when", "Created", 120)], row_height=28)
        self.best_view, self.best_model, _ = build_table([
            Column("title", "Best-performing prompts", 200), Column("score", "Score", 60, right=True),
            Column("n", "Evaluated runs", 100, right=True)], row_height=28)
        self.activity_view, self.activity_model, _ = build_table([
            Column("when", "When", 120), Column("event", "Recent activity")], row_height=28)
        for view in (self.recent_view, self.best_view, self.activity_view):
            view.setMinimumHeight(190)
            view.setSortingEnabled(False)
            card = Card()
            card.layout().addWidget(view)
            lists.addWidget(card, 1)
        col.addLayout(lists)
        self.note = hint("")
        col.addWidget(self.note)
        col.addStretch(1)
        self.banner_button.clicked.connect(self._banner_primary)
        self.banner_secondary.clicked.connect(self._banner_secondary)
        self._mode = ""

    # ---- data ----

    def refresh(self) -> None:
        a = self.ctx.analytics

        def job(_ctx):  # noqa: ANN001
            return {"ov": a.overview(), "activity": a.daily_activity(30), "cost": a.daily_cost(30),
                    "usage": a.model_usage(), "crit": a.criterion_averages(), "best": a.best_prompts(),
                    "recent": a.recent_experiments(), "events": a.recent_activity()}

        self.run_bg(job, on_result=self._render, label="Loading dashboard")

    def _render(self, d: dict) -> None:
        ov = d["ov"]
        self.t_prompts.set_value(str(ov.prompts))
        self.t_experiments.set_value(str(ov.experiments))
        self.t_models.set_value(f"{ov.models_enabled} / {ov.models}")
        self.t_requests.set_value(f"{ov.requests:,}")
        self.t_latency.set_value(fmt_ms(ov.avg_latency_ms))
        self.t_cost.set_value(fmt_cost(ov.total_cost_usd))
        if ov.runs_without_cost:
            self.t_cost.setToolTip(f"{ov.runs_without_cost} successful run(s) have no cost because pricing is not configured for that model.")
        else:
            self.t_cost.setToolTip("Estimated from token counts and the per-million-token prices configured in the Model Registry.")

        if ov.has_demo_data:
            self._mode = "demo"
            self.banner_text.setText("Demo data is present. Figures below include synthetic runs produced by the offline mock provider.")
            self.banner_text.setObjectName("warning")
            self.banner_button.setText("Remove demo data")
            self.banner_button.setObjectName("danger")
            self.banner_secondary.hide()
            self.banner.show()
        elif ov.requests == 0 and ov.prompts == 0:
            self._mode = "empty"
            self.banner_text.setText("No data yet. Create a prompt and run an experiment, or load clearly labeled demo data to explore the interface.")
            self.banner_text.setObjectName("secondary")
            self.banner_button.setText("Load demo data")
            self.banner_button.setObjectName("primary")
            self.banner_secondary.setText("Create a prompt")
            self.banner_secondary.show()
            self.banner.show()
        else:
            self._mode = ""
            self.banner.hide()
        for w in (self.banner_text, self.banner_button):
            w.style().unpolish(w)
            w.style().polish(w)

        days = [day for day, _r, _e in d["activity"]]
        self.c_activity.set_data(day_labels(days), [r for _d, r, _e in d["activity"]], empty_message="No runs in the last 30 days")
        self.c_usage.set_data([_short_model(l) for l, _n in d["usage"]], [n for _l, n in d["usage"]], empty_message="No runs yet")
        self.c_scores.set_data([n for n, _v, _c in d["crit"]], [v for _n, v, _c in d["crit"]], y_max=100,
                               color=theme.ACCENT_2, empty_message="No evaluations yet")
        costs = d["cost"]
        self.c_cost.set_series(day_labels([day for day, _c in costs]), [("cost", [c for _d, c in costs], theme.ACCENT)],
                               empty_message="No cost data (configure model prices)")
        self.recent_model.set_rows([{"name": one_line(r.name, 40), "status": r.status,
                                     "runs": r.runs, "when": fmt_dt(r.created_at)} for r in d["recent"]])
        self.best_model.set_rows([{"title": one_line(t, 40), "score": fmt_score(s), "n": n} for t, s, n in d["best"]])
        self.activity_model.set_rows([{"when": fmt_dt(w), "event": one_line(e, 60)} for w, e in d["events"]])
        self.note.setText("All figures are computed from stored experiment runs and evaluations. Cost is an estimate from configured prices; "
                          "token counts marked '~' are estimated when a provider does not report usage.")

    # ---- banner actions ----

    def _banner_primary(self) -> None:
        if self._mode == "demo":
            if confirm(self, "Remove demo data",
                       "This deletes the demo project, demo models, demo datasets and every demo experiment. Your own data is not affected.",
                       ok="Remove", danger=True):
                self.run_bg(lambda _c: demo.remove_demo(self.ctx), on_result=lambda _r: self._demo_done("Demo data removed"),
                            label="Removing demo data")
        elif self._mode == "empty":
            self.run_bg(lambda _c: demo.seed_demo(self.ctx), on_result=lambda _r: self._demo_done("Demo data loaded"),
                        label="Loading demo data")

    def _banner_secondary(self) -> None:
        self.state.navigate.emit("prompts", {"new": True})

    def _demo_done(self, message: str) -> None:
        self.toast(message, "success")
        self.notify("all")
