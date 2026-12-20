"""PROMPTLAB-specific dialogs built on the kit Dialog."""

from __future__ import annotations

import html

from PyQt6.QtWidgets import QTextBrowser

from ..core.services.prompts import SectionDiff
from ..core.domain.template import SECTION_LABELS
from . import theme
from .dialogs import Dialog


def diff_html(diffs: list[SectionDiff]) -> str:
    parts: list[str] = []
    changed = [d for d in diffs if d.changed]
    if not changed:
        return f'<p style="color:{theme.TEXT_SECONDARY}">The two versions are identical.</p>'
    for diff in changed:
        parts.append(f'<h4 style="color:{theme.TEXT_PRIMARY};margin:14px 0 4px 0">{html.escape(SECTION_LABELS[diff.section])}</h4>')
        parts.append('<pre style="margin:0;font-family:monospace">')
        for line in diff.lines:
            esc = html.escape(line)
            if line.startswith("+++") or line.startswith("---"):
                color = theme.TEXT_TERTIARY
            elif line.startswith("@@"):
                color = theme.ACCENT_2
            elif line.startswith("+"):
                color = theme.ACCENT
            elif line.startswith("-"):
                color = theme.DANGER
            else:
                color = theme.TEXT_SECONDARY
            parts.append(f'<span style="color:{color}">{esc}</span>')
        parts.append("</pre>")
    return "\n".join(parts)


def show_diff(parent, title: str, diffs: list[SectionDiff]) -> None:
    dlg = Dialog(parent, title, width=760)
    view = QTextBrowser()
    view.setMinimumHeight(420)
    view.setHtml(diff_html(diffs))
    dlg.add_content(view)
    dlg.add_button("Close", role="primary", on_click=dlg.accept, default=True)
    dlg.exec()
