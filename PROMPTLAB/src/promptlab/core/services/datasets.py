"""Test datasets and test cases."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..database.models import TestCase, TestDataset
from ..database.session import Database
from ..errors import NotFoundError, ValidationFailure
from .dataset_io import CaseData, ImportReport, export_csv, export_json, parse_file, validate_case
from .prompts import normalize_tags


@dataclass
class DatasetInfo:
    id: int
    name: str
    description: str
    case_count: int
    is_demo: bool


@dataclass
class CaseInfo:
    id: int
    dataset_id: int
    position: int
    category: str
    input_variables: dict[str, str]
    expected_output: str | None
    tags: list[str]
    metadata: dict


def _case_info(row: TestCase) -> CaseInfo:
    return CaseInfo(row.id, row.dataset_id, row.position, row.category, dict(row.input_variables or {}),
                    row.expected_output, list(row.tags or []), dict(row.metadata_json or {}))


class DatasetService:
    def __init__(self, db: Database) -> None:
        self._db = db

    def create(self, name: str, description: str = "", *, project_id: int | None = None, is_demo: bool = False) -> DatasetInfo:
        name = name.strip()
        if not name:
            raise ValidationFailure("Dataset name must not be empty.")
        try:
            with self._db.session_scope() as session:
                row = TestDataset(name=name[:120], description=description.strip(), project_id=project_id, is_demo=is_demo)
                session.add(row)
                session.flush()
                return DatasetInfo(row.id, row.name, row.description, 0, row.is_demo)
        except IntegrityError:
            raise ValidationFailure(f"A dataset named '{name}' already exists.") from None

    def list(self) -> list[DatasetInfo]:
        with self._db.session_scope() as session:
            counts = dict(session.execute(select(TestCase.dataset_id, func.count()).group_by(TestCase.dataset_id)).all())
            rows = session.scalars(select(TestDataset).order_by(TestDataset.name)).all()
            return [DatasetInfo(r.id, r.name, r.description, counts.get(r.id, 0), r.is_demo) for r in rows]

    def get(self, dataset_id: int) -> DatasetInfo:
        for info in self.list():
            if info.id == dataset_id:
                return info
        raise NotFoundError("Dataset not found.")

    def update(self, dataset_id: int, name: str, description: str) -> None:
        if not name.strip():
            raise ValidationFailure("Dataset name must not be empty.")
        try:
            with self._db.session_scope() as session:
                row = session.get(TestDataset, dataset_id)
                if row is None:
                    raise NotFoundError("Dataset not found.")
                row.name, row.description = name.strip()[:120], description.strip()
        except IntegrityError:
            raise ValidationFailure(f"A dataset named '{name.strip()}' already exists.") from None

    def delete(self, dataset_id: int) -> None:
        with self._db.session_scope() as session:
            row = session.get(TestDataset, dataset_id)
            if row is None:
                raise NotFoundError("Dataset not found.")
            session.delete(row)

    # ---- cases ----

    def list_cases(self, dataset_id: int, *, category: str | None = None) -> list[CaseInfo]:
        with self._db.session_scope() as session:
            stmt = select(TestCase).where(TestCase.dataset_id == dataset_id).order_by(TestCase.position, TestCase.id)
            if category:
                stmt = stmt.where(TestCase.category == category)
            return [_case_info(r) for r in session.scalars(stmt)]

    def categories(self, dataset_id: int) -> list[str]:
        with self._db.session_scope() as session:
            return [c for c in session.scalars(select(TestCase.category).where(TestCase.dataset_id == dataset_id)
                                               .distinct().order_by(TestCase.category)) if c]

    def _checked(self, case: CaseData) -> CaseData:
        case.tags = normalize_tags(case.tags)
        problems = validate_case(case)
        if problems:
            raise ValidationFailure("Invalid test case.", problems)
        return case

    def add_case(self, dataset_id: int, case: CaseData) -> CaseInfo:
        case = self._checked(case)
        with self._db.session_scope() as session:
            if session.get(TestDataset, dataset_id) is None:
                raise NotFoundError("Dataset not found.")
            position = (session.scalar(select(func.max(TestCase.position)).where(TestCase.dataset_id == dataset_id)) or 0) + 1
            row = TestCase(dataset_id=dataset_id, position=position, category=case.category,
                           input_variables=case.input_variables, expected_output=case.expected_output,
                           tags=case.tags, metadata_json=case.metadata)
            session.add(row)
            session.flush()
            return _case_info(row)

    def update_case(self, case_id: int, case: CaseData) -> CaseInfo:
        case = self._checked(case)
        with self._db.session_scope() as session:
            row = session.get(TestCase, case_id)
            if row is None:
                raise NotFoundError("Test case not found.")
            row.category, row.input_variables, row.expected_output = case.category, case.input_variables, case.expected_output
            row.tags, row.metadata_json = case.tags, case.metadata
            session.flush()
            return _case_info(row)

    def delete_cases(self, case_ids: list[int]) -> int:
        with self._db.session_scope() as session:
            count = 0
            for cid in case_ids:
                row = session.get(TestCase, cid)
                if row is not None:
                    session.delete(row)
                    count += 1
            return count

    # ---- import and export ----

    def preview_import(self, path: Path) -> ImportReport:
        return parse_file(path)

    def import_cases(self, dataset_id: int, report: ImportReport) -> int:
        """Append the valid cases from a previously parsed report in one transaction."""
        with self._db.session_scope() as session:
            if session.get(TestDataset, dataset_id) is None:
                raise NotFoundError("Dataset not found.")
            position = session.scalar(select(func.max(TestCase.position)).where(TestCase.dataset_id == dataset_id)) or 0
            for case in report.cases:
                position += 1
                session.add(TestCase(dataset_id=dataset_id, position=position, category=case.category,
                                     input_variables=case.input_variables, expected_output=case.expected_output,
                                     tags=normalize_tags(case.tags), metadata_json=case.metadata))
            return len(report.cases)

    def export(self, dataset_id: int, path: Path) -> int:
        cases = [CaseData(c.input_variables, c.expected_output, c.category, c.tags, c.metadata)
                 for c in self.list_cases(dataset_id)]
        if Path(path).suffix.lower() == ".csv":
            export_csv(cases, path)
        elif Path(path).suffix.lower() == ".json":
            export_json(cases, path)
        else:
            raise ValidationFailure("Export file must end in .csv or .json.")
        return len(cases)
