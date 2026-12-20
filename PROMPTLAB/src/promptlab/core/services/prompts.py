"""Prompt library: prompts, immutable versions, drafts, tags, folders, diffs."""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database.models import ExperimentRun, Prompt, PromptTag, PromptVersion, utcnow
from ..database.session import Database
from ..domain.template import (
    SECTION_KEYS, PromptSections, content_hash, sections_from_dict,
)
from ..errors import InUseError, NotFoundError, ValidationFailure

MAX_TAG_LEN = 50
MAX_FOLDER_DEPTH = 5


@dataclass
class VersionInfo:
    id: int
    prompt_id: int
    version_number: int
    sections: PromptSections
    note: str
    source: str
    created_at: datetime


@dataclass
class PromptSummary:
    id: int
    project_id: int
    title: str
    folder: str
    description: str
    tags: list[str]
    latest_version_id: int
    latest_version: int
    has_draft: bool
    updated_at: datetime


@dataclass
class SaveResult:
    version: VersionInfo
    created: bool  # False when the content was not meaningfully different


@dataclass
class SectionDiff:
    section: str
    changed: bool
    lines: list[str] = field(default_factory=list)  # unified diff lines


def normalize_folder(folder: str) -> str:
    parts = [p.strip() for p in folder.replace("\\", "/").split("/") if p.strip()]
    if len(parts) > MAX_FOLDER_DEPTH:
        raise ValidationFailure(f"Folders can be at most {MAX_FOLDER_DEPTH} levels deep.")
    if any(len(p) > 60 for p in parts):
        raise ValidationFailure("Folder names must be at most 60 characters.")
    return "/".join(parts)


def normalize_tags(tags) -> list[str]:  # noqa: ANN001
    out: dict[str, None] = {}
    for tag in tags:
        value = str(tag).strip().lower()
        if not value:
            continue
        if len(value) > MAX_TAG_LEN:
            raise ValidationFailure(f"Tags must be at most {MAX_TAG_LEN} characters.")
        out.setdefault(value, None)
    return list(out)


def _version_info(row: PromptVersion) -> VersionInfo:
    return VersionInfo(row.id, row.prompt_id, row.version_number, sections_from_dict(row.sections), row.note,
                       row.source, row.created_at)


class PromptService:
    def __init__(self, db: Database) -> None:
        self._db = db

    # ---- creation and listing ----

    def create_prompt(self, project_id: int, title: str, sections: PromptSections | None = None, *, folder: str = "",
                      tags=(), description: str = "") -> PromptSummary:  # noqa: ANN001
        title = title.strip()
        if not title:
            raise ValidationFailure("Prompt title must not be empty.")
        if len(title) > 200:
            raise ValidationFailure("Prompt title must be at most 200 characters.")
        sections = sections or PromptSections()
        with self._db.session_scope() as session:
            prompt = Prompt(project_id=project_id, title=title, folder=normalize_folder(folder),
                            description=description.strip())
            session.add(prompt)
            session.flush()
            session.add(PromptVersion(prompt_id=prompt.id, version_number=1, sections=sections.as_dict(),
                                      content_hash=content_hash(sections), note="Initial version", source="manual"))
            for tag in normalize_tags(tags):
                session.add(PromptTag(prompt_id=prompt.id, name=tag))
            session.flush()
            return self._summary(session, prompt.id)

    def _summary(self, session: Session, prompt_id: int) -> PromptSummary:
        prompt = session.get(Prompt, prompt_id)
        if prompt is None:
            raise NotFoundError("Prompt not found.")
        latest = session.scalars(select(PromptVersion).where(PromptVersion.prompt_id == prompt_id)
                                 .order_by(PromptVersion.version_number.desc()).limit(1)).one()
        tags = list(session.scalars(select(PromptTag.name).where(PromptTag.prompt_id == prompt_id).order_by(PromptTag.name)))
        return PromptSummary(prompt.id, prompt.project_id, prompt.title, prompt.folder, prompt.description, tags,
                             latest.id, latest.version_number, prompt.draft_sections is not None, prompt.updated_at)

    def get_summary(self, prompt_id: int) -> PromptSummary:
        with self._db.session_scope() as session:
            return self._summary(session, prompt_id)

    def list_prompts(self, *, project_id: int | None = None, folder: str | None = None, tag: str | None = None,
                     query: str | None = None) -> list[PromptSummary]:
        """Filter by project, folder prefix, tag and a free-text query over title, description,
        tags and the latest version text."""
        with self._db.session_scope() as session:
            stmt = select(Prompt.id).order_by(Prompt.updated_at.desc(), Prompt.id.desc())
            if project_id is not None:
                stmt = stmt.where(Prompt.project_id == project_id)
            ids = list(session.scalars(stmt))
            result = [self._summary(session, pid) for pid in ids]
            if folder:
                f = normalize_folder(folder)
                result = [p for p in result if p.folder == f or p.folder.startswith(f + "/")]
            if tag:
                t = tag.strip().lower()
                result = [p for p in result if t in p.tags]
            if query and query.strip():
                needle = query.strip().lower()
                matched = []
                for p in result:
                    version = session.get(PromptVersion, p.latest_version_id)
                    haystack = " ".join([p.title, p.description, " ".join(p.tags),
                                         " ".join(str(v) for v in (version.sections or {}).values())]).lower()
                    if needle in haystack:
                        matched.append(p)
                result = matched
            return result

    def list_folders(self, project_id: int | None = None) -> list[str]:
        with self._db.session_scope() as session:
            stmt = select(Prompt.folder).distinct()
            if project_id is not None:
                stmt = stmt.where(Prompt.project_id == project_id)
            folders: set[str] = set()
            for value in session.scalars(stmt):
                parts = value.split("/") if value else []
                for i in range(1, len(parts) + 1):
                    folders.add("/".join(parts[:i]))
            return sorted(folders)

    def list_tags(self) -> list[str]:
        with self._db.session_scope() as session:
            return list(session.scalars(select(PromptTag.name).distinct().order_by(PromptTag.name)))

    # ---- editing: drafts and versions ----

    def get_editable_sections(self, prompt_id: int) -> tuple[PromptSections, str]:
        """Draft if one exists, otherwise the latest version. Second value is 'draft' or 'v<N>'."""
        with self._db.session_scope() as session:
            prompt = session.get(Prompt, prompt_id)
            if prompt is None:
                raise NotFoundError("Prompt not found.")
            if prompt.draft_sections is not None:
                return sections_from_dict(prompt.draft_sections), "draft"
            latest = session.scalars(select(PromptVersion).where(PromptVersion.prompt_id == prompt_id)
                                     .order_by(PromptVersion.version_number.desc()).limit(1)).one()
            return sections_from_dict(latest.sections), f"v{latest.version_number}"

    def save_draft(self, prompt_id: int, sections: PromptSections) -> None:
        """Store work in progress. Never creates or alters a version."""
        with self._db.session_scope() as session:
            prompt = session.get(Prompt, prompt_id)
            if prompt is None:
                raise NotFoundError("Prompt not found.")
            latest = session.scalars(select(PromptVersion).where(PromptVersion.prompt_id == prompt_id)
                                     .order_by(PromptVersion.version_number.desc()).limit(1)).one()
            if content_hash(sections) == latest.content_hash:
                prompt.draft_sections = None
                prompt.draft_updated_at = None
            else:
                prompt.draft_sections = sections.as_dict()
                prompt.draft_updated_at = utcnow()

    def discard_draft(self, prompt_id: int) -> None:
        with self._db.session_scope() as session:
            prompt = session.get(Prompt, prompt_id)
            if prompt is not None:
                prompt.draft_sections = None
                prompt.draft_updated_at = None

    def save_version(self, prompt_id: int, sections: PromptSections, note: str = "", *, source: str = "manual") -> SaveResult:
        """Snapshot as a new version when the content differs meaningfully (whitespace-only
        changes do not count). Existing versions are never modified."""
        with self._db.session_scope() as session:
            prompt = session.get(Prompt, prompt_id)
            if prompt is None:
                raise NotFoundError("Prompt not found.")
            latest = session.scalars(select(PromptVersion).where(PromptVersion.prompt_id == prompt_id)
                                     .order_by(PromptVersion.version_number.desc()).limit(1)).one()
            digest = content_hash(sections)
            if digest == latest.content_hash:
                prompt.draft_sections = None
                prompt.draft_updated_at = None
                return SaveResult(_version_info(latest), created=False)
            row = PromptVersion(prompt_id=prompt_id, version_number=latest.version_number + 1,
                                sections=sections.as_dict(), content_hash=digest, note=note.strip()[:300], source=source)
            session.add(row)
            prompt.draft_sections = None
            prompt.draft_updated_at = None
            prompt.updated_at = utcnow()
            session.flush()
            return SaveResult(_version_info(row), created=True)

    def list_versions(self, prompt_id: int) -> list[VersionInfo]:
        with self._db.session_scope() as session:
            rows = session.scalars(select(PromptVersion).where(PromptVersion.prompt_id == prompt_id)
                                   .order_by(PromptVersion.version_number.desc())).all()
            return [_version_info(r) for r in rows]

    def get_version(self, version_id: int) -> VersionInfo:
        with self._db.session_scope() as session:
            row = session.get(PromptVersion, version_id)
            if row is None:
                raise NotFoundError("Version not found.")
            return _version_info(row)

    def restore_version(self, prompt_id: int, version_id: int) -> SaveResult:
        """Copy an old version forward as a new version; history stays intact."""
        old = self.get_version(version_id)
        if old.prompt_id != prompt_id:
            raise ValidationFailure("Version does not belong to this prompt.")
        return self.save_version(prompt_id, old.sections, f"Restored from v{old.version_number}", source="restore")

    # ---- comparison ----

    @staticmethod
    def diff_sections(a: PromptSections, b: PromptSections, a_label: str = "A", b_label: str = "B") -> list[SectionDiff]:
        diffs = []
        for key in SECTION_KEYS:
            left, right = getattr(a, key).splitlines(), getattr(b, key).splitlines()
            lines = list(difflib.unified_diff(left, right, a_label, b_label, lineterm="", n=2))
            diffs.append(SectionDiff(key, changed=left != right, lines=lines))
        return diffs

    def diff_versions(self, version_a: int, version_b: int) -> list[SectionDiff]:
        a, b = self.get_version(version_a), self.get_version(version_b)
        return self.diff_sections(a.sections, b.sections, f"v{a.version_number}", f"v{b.version_number}")

    # ---- metadata and lifecycle ----

    def update_details(self, prompt_id: int, title: str, description: str, folder: str) -> None:
        title = title.strip()
        if not title:
            raise ValidationFailure("Prompt title must not be empty.")
        with self._db.session_scope() as session:
            prompt = session.get(Prompt, prompt_id)
            if prompt is None:
                raise NotFoundError("Prompt not found.")
            prompt.title, prompt.description, prompt.folder = title[:200], description.strip(), normalize_folder(folder)

    def set_tags(self, prompt_id: int, tags) -> list[str]:  # noqa: ANN001
        clean = normalize_tags(tags)
        with self._db.session_scope() as session:
            if session.get(Prompt, prompt_id) is None:
                raise NotFoundError("Prompt not found.")
            existing = {t.name: t for t in session.scalars(select(PromptTag).where(PromptTag.prompt_id == prompt_id))}
            for name, row in existing.items():
                if name not in clean:
                    session.delete(row)
            for name in clean:
                if name not in existing:
                    session.add(PromptTag(prompt_id=prompt_id, name=name))
        return clean

    def duplicate_prompt(self, prompt_id: int) -> PromptSummary:
        sections, _ = self.get_editable_sections(prompt_id)
        summary = self.get_summary(prompt_id)
        with self._db.session_scope() as session:
            prompt = Prompt(project_id=summary.project_id, title=f"{summary.title} (copy)"[:200], folder=summary.folder,
                            description=summary.description)
            session.add(prompt)
            session.flush()
            session.add(PromptVersion(prompt_id=prompt.id, version_number=1, sections=sections.as_dict(),
                                      content_hash=content_hash(sections), note=f"Duplicated from '{summary.title}'",
                                      source="duplicate"))
            for tag in summary.tags:
                session.add(PromptTag(prompt_id=prompt.id, name=tag))
            session.flush()
            return self._summary(session, prompt.id)

    def run_count(self, prompt_id: int) -> int:
        with self._db.session_scope() as session:
            return session.scalar(
                select(func.count()).select_from(ExperimentRun).join(PromptVersion, ExperimentRun.prompt_version_id == PromptVersion.id)
                .where(PromptVersion.prompt_id == prompt_id)) or 0

    def delete_prompt(self, prompt_id: int, *, force: bool = False) -> None:
        """Refuses when experiment runs exist unless forced, so history is not lost by accident."""
        runs = self.run_count(prompt_id)
        if runs and not force:
            raise InUseError(f"This prompt has {runs} experiment run(s).", runs)
        with self._db.session_scope() as session:
            prompt = session.get(Prompt, prompt_id)
            if prompt is None:
                raise NotFoundError("Prompt not found.")
            session.delete(prompt)
