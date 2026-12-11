"""Report data model and exporters. Pure Python, no Qt."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime

from .formatting import NA

TOOL_NAME = "System Information"
TOOL_VERSION = "1.0.0"


@dataclass
class Row:
    label: str
    value: str


@dataclass
class Group:
    title: str
    rows: list[Row] = field(default_factory=list)

    def add(self, label: str, value: object, *, show_na: bool = False) -> "Group":
        """Append a row. Empty values are skipped unless show_na is set."""
        if value is None or value == "":
            if not show_na:
                return self
            value = NA
        self.rows.append(Row(label, str(value)))
        return self


@dataclass
class Section:
    key: str
    title: str
    groups: list[Group] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    error: str | None = None

    def group(self, title: str) -> Group:
        created = Group(title)
        self.groups.append(created)
        return created

    def note(self, text: str) -> None:
        if text not in self.notes:
            self.notes.append(text)

    def prune(self) -> "Section":
        self.groups = [g for g in self.groups if g.rows]
        return self

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "title": self.title,
            "error": self.error,
            "notes": list(self.notes),
            "groups": [
                {"title": g.title, "rows": [{"label": r.label, "value": r.value} for r in g.rows]}
                for g in self.groups
            ],
        }

    def to_text(self) -> str:
        lines = [self.title.upper(), "=" * len(self.title)]
        if self.error:
            lines.append(f"Error: {self.error}")
        for group in self.groups:
            lines.append("")
            lines.append(f"[{group.title}]")
            width = max((len(r.label) for r in group.rows), default=0)
            for row in group.rows:
                lines.append(f"  {row.label.ljust(width)} : {row.value}")
        if self.notes:
            lines.append("")
            lines.append("Notes")
            lines.extend(f"  - {n}" for n in self.notes)
        return "\n".join(lines)

    def to_markdown(self) -> str:
        lines = [f"## {self.title}"]
        if self.error:
            lines += ["", f"Error: {self.error}"]
        for group in self.groups:
            lines += ["", f"### {group.title}", "", "| Property | Value |", "| --- | --- |"]
            for row in group.rows:
                label = row.label.replace("|", "\\|")
                value = row.value.replace("|", "\\|").replace("\n", " ")
                lines.append(f"| {label} | {value} |")
        if self.notes:
            lines += ["", "Notes:", ""]
            lines.extend(f"- {n}" for n in self.notes)
        return "\n".join(lines)


@dataclass
class Report:
    sections: list[Section] = field(default_factory=list)
    generated: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    def to_dict(self) -> dict:
        return {
            "tool": TOOL_NAME,
            "version": TOOL_VERSION,
            "generated": self.generated,
            "sections": [s.to_dict() for s in self.sections],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False)

    def to_text(self) -> str:
        head = f"{TOOL_NAME} report ({self.generated})"
        blocks = [head, "#" * len(head)]
        blocks.extend("\n" + s.to_text() for s in self.sections)
        return "\n".join(blocks) + "\n"

    def to_markdown(self) -> str:
        head = f"# {TOOL_NAME} report\n\nGenerated: {self.generated}\n\n"
        return head + "\n\n".join(s.to_markdown() for s in self.sections) + "\n"
