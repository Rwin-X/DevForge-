"""Autosave file used to recover after a crash."""
from pathlib import Path

from . import project


class Recovery:
    def __init__(self, folder: str | Path):
        self.path = Path(folder) / "autosave.netcanvas.json"

    def save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        project.write(data, self.path)

    def pending(self):
        """The recovered topology, or None. A damaged file is set aside, never deleted."""
        if not self.path.exists():
            return None
        try:
            return project.load(self.path)
        except project.ProjectError:
            self.path.replace(self.path.with_suffix(".damaged"))
            return None

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)
