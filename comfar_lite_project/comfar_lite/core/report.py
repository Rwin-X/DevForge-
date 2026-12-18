"""Bilingual (English | Persian, side by side) HTML report. Pure Python, no Qt."""
from __future__ import annotations

from html import escape
from typing import Optional

from .calc import Result
from .i18n import fmt_cell, fmt_num, fmt_pct, header_text, tr, tr_label
from .model import Project
from .studies import Table, build_study

LIGHT = {"fg": "#1a1a1a", "muted": "#666666", "line": "#cccccc", "head": "#f0f0f0"}


def _pairs_table(pairs: list, c: dict) -> str:
    out = ['<table width="100%" cellspacing="0" cellpadding="4" style="border-collapse:collapse">']
    for label, value in pairs:
        out.append(f'<tr><td style="border-bottom:1px solid {c["line"]}">{escape(label)}</td>'
                   f'<td align="right" style="border-bottom:1px solid {c["line"]}">{escape(value)}</td></tr>')
    out.append("</table>")
    return "".join(out)


def table_html(t: Table, lang: str, c: dict, small: bool = False) -> str:
    size = ";font-size:small" if small else ""
    head = "".join(f'<th align="right" style="background:{c["head"]}">{escape(header_text(h, lang))}</th>'
                   for h in t.headers)
    body = []
    for row in t.rows:
        cells = "".join(f'<td align="right" style="border-bottom:1px solid {c["line"]}">'
                        f'{escape(fmt_cell(v, row.fmt_at(j), lang))}</td>' for j, v in enumerate(row.values))
        label = escape(tr_label(row.label, lang))
        label = f"<b>{label}</b>" if row.bold else label
        body.append(f'<tr><td style="border-bottom:1px solid {c["line"]}">{label}</td>{cells}</tr>')
    return (f'<table width="100%" cellspacing="0" cellpadding="3" style="border-collapse:collapse{size}">'
            f'<tr><th align="left" style="background:{c["head"]}"></th>{head}</tr>' + "".join(body) + "</table>")


def _na(v, lang: str, d: int = 1) -> str:
    return fmt_num(v, lang, d) if v is not None else tr("na", lang)


def _column(p: Project, r: Result, lang: str, c: dict) -> str:
    m = r.metrics
    t = lambda k: tr(k, lang)
    n = lambda v, d=0: fmt_num(v, lang, d)
    summary = [
        (t("f.name"), p.name),
        (t("f.dom_cur"), p.domestic_currency),
        (t("f.for_cur"), p.foreign_currency),
        (t("rep.exchange"), n(p.exchange_rate, 2)),
        (t("rep.horizon"), f"{n(p.construction_years)} + {n(p.operation_years)}"),
        (t("f.infl_dom"), fmt_pct(p.inflation_domestic, lang)),
        (t("f.infl_for"), fmt_pct(p.inflation_foreign, lang)),
        (t("f.disc"), fmt_pct(p.discount_rate, lang)),
        (t("f.disc_eq"), fmt_pct(p.equity_discount_rate, lang)),
        (t("f.tax"), fmt_pct(p.tax_rate, lang)),
        (t("m.total_capital"), n(m["total_capital"])),
        (t("src.equity"), n(m["src_equity"])),
        (t("src.lt"), n(m["src_lt"])),
    ]
    indicators = [
        (t("m.npv"), n(m["npv"])), (t("m.irr"), fmt_pct(m["irr"], lang)),
        (t("m.mirr"), fmt_pct(m["mirr"], lang)), (t("m.payback"), _na(m["payback"], lang)),
        (t("m.payback_disc"), _na(m["payback_disc"], lang)), (t("m.pi"), _na(m["pi"], lang, 2)),
        (t("m.npv_eq"), n(m["npv_equity"])), (t("m.irr_eq"), fmt_pct(m["irr_equity"], lang)),
        (t("m.dscr_min"), _na(m["dscr_min"], lang, 2)), (t("m.dscr_avg"), _na(m["dscr_avg"], lang, 2)),
        (t("m.be"), fmt_pct(m["break_even"], lang)),
    ]
    warn = "".join(f'<p style="color:{c["muted"]}">{escape(t(w))}</p>' for w in r.warnings)
    parts = [f'<h2>{escape(t("rep.title"))}</h2>',
             f'<p style="color:{c["muted"]}"><small>{escape(t("rep.disclaimer"))}</small></p>',
             f'<h3>{escape(t("rep.summary"))}</h3>{_pairs_table(summary, c)}',
             f'<h3>{escape(t("rep.indicators"))}</h3>{_pairs_table(indicators, c)}{warn}']
    for key in ("fixed_investment", "total_capital", "cost_price"):
        tab = build_study(key, p, r)
        parts.append(f'<h3>{escape(t("st." + key))}</h3>{table_html(tab, lang, c, small=True)}')
        if tab.note:
            parts.append(f'<p style="color:{c["muted"]}"><small>{escape(t(tab.note))}</small></p>')
    for key in ("revenue_cost", "financing"):
        parts.append(f'<h3>{escape(t("st." + key))} ({escape(p.domestic_currency)})</h3>'
                     f'{table_html(build_study(key, p, r), lang, c, small=True)}')
    return "".join(parts)


def build_report_html(p: Project, r: Result, colors: Optional[dict] = None) -> str:
    c = colors or LIGHT
    left = _column(p, r, "en", c)
    right = _column(p, r, "fa", c)
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8">'
        f"<title>{escape(p.name)}</title></head>"
        f'<body style="color:{c["fg"]};font-family:Vazirmatn,Tahoma,Arial,sans-serif">'
        '<table width="100%" cellspacing="0" cellpadding="12"><tr>'
        f'<td width="50%" valign="top" dir="ltr" align="left">{left}</td>'
        f'<td width="50%" valign="top" dir="rtl" align="right">{right}</td>'
        "</tr></table></body></html>"
    )
