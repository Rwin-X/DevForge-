"""Project files: plain JSON."""
from __future__ import annotations

import json
from pathlib import Path

from .model import Project

FORMAT_VERSION = 1


def save_project(path: str | Path, project: Project) -> None:
    data = {"format": FORMAT_VERSION, "project": project.to_dict()}
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def load_project(path: str | Path) -> Project:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return Project.from_dict(data["project"])
