"""Projects."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..database.models import Project, Prompt
from ..database.session import Database
from ..errors import InUseError, NotFoundError, ValidationFailure


@dataclass
class ProjectInfo:
    id: int
    name: str
    description: str
    is_demo: bool
    prompt_count: int


class ProjectService:
    def __init__(self, db: Database) -> None:
        self._db = db

    def create(self, name: str, description: str = "", *, is_demo: bool = False) -> Project:
        name = name.strip()
        if not name:
            raise ValidationFailure("Project name must not be empty.")
        if len(name) > 120:
            raise ValidationFailure("Project name must be at most 120 characters.")
        try:
            with self._db.session_scope() as session:
                project = Project(name=name, description=description.strip(), is_demo=is_demo)
                session.add(project)
                session.flush()
                return project
        except IntegrityError:
            raise ValidationFailure(f"A project named '{name}' already exists.") from None

    def list(self) -> list[ProjectInfo]:
        with self._db.session_scope() as session:
            counts = dict(session.execute(select(Prompt.project_id, func.count()).group_by(Prompt.project_id)).all())
            projects = session.scalars(select(Project).order_by(Project.name)).all()
            return [ProjectInfo(p.id, p.name, p.description, p.is_demo, counts.get(p.id, 0)) for p in projects]

    def get(self, project_id: int) -> Project:
        with self._db.session_scope() as session:
            project = session.get(Project, project_id)
            if project is None:
                raise NotFoundError("Project not found.")
            return project

    def rename(self, project_id: int, name: str, description: str | None = None) -> None:
        name = name.strip()
        if not name:
            raise ValidationFailure("Project name must not be empty.")
        try:
            with self._db.session_scope() as session:
                project = session.get(Project, project_id)
                if project is None:
                    raise NotFoundError("Project not found.")
                project.name = name
                if description is not None:
                    project.description = description.strip()
        except IntegrityError:
            raise ValidationFailure(f"A project named '{name}' already exists.") from None

    def delete(self, project_id: int, *, force: bool = False) -> None:
        """Deleting a project removes its prompts, versions, experiments and runs. Refused unless forced."""
        with self._db.session_scope() as session:
            project = session.get(Project, project_id)
            if project is None:
                raise NotFoundError("Project not found.")
            count = session.scalar(select(func.count()).select_from(Prompt).where(Prompt.project_id == project_id)) or 0
            if count and not force:
                raise InUseError(f"Project contains {count} prompt(s).", count)
            session.delete(project)
