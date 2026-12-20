"""CSV and JSON import and export for test datasets. Pure Python; treats files as untrusted.

CSV layout: reserved columns `expected_output`, `category`, `tags` (semicolon separated) and
`metadata` (a JSON object as text). Every other column is an input variable.
JSON layout: a list of objects (or {"cases": [...]}) with `input_variables` or flat keys.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..domain.template import is_reserved_name

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_ROWS = 10_000
MAX_CELL_CHARS = 50_000
MAX_VARIABLES = 100
RESERVED_COLUMNS = ("expected_output", "category", "tags", "metadata")
_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_FORMULA_START = ("=", "+", "@", "\t", "\r")


@dataclass
class CaseData:
    input_variables: dict[str, str]
    expected_output: str | None = None
    category: str = ""
    tags: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ImportIssue:
    row: int  # 1-based data row, 0 for file-level problems
    message: str

    def __str__(self) -> str:
        return self.message if self.row == 0 else f"Row {self.row}: {self.message}"


@dataclass
class ImportReport:
    cases: list[CaseData] = field(default_factory=list)
    issues: list[ImportIssue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.cases) and not any(i.row == 0 for i in self.issues)


def _dangerous(value: str) -> bool:
    if value.startswith(_FORMULA_START):
        return True
    if value.startswith("-"):
        try:
            float(value)
            return False
        except ValueError:
            return True
    return False


def neutralize(value: str) -> str:
    """Prefix an apostrophe so spreadsheet software does not evaluate the cell as a formula."""
    return "'" + value if _dangerous(value) else value


def restore(value: str) -> str:
    return value[1:] if value.startswith("'") and len(value) > 1 and _dangerous(value[1:]) else value


def validate_variable_name(name: str) -> str | None:
    if not _NAME_RE.match(name):
        return f"'{name}' is not a valid variable name (letters, digits, underscore; must not start with a digit)"
    if is_reserved_name(name):
        return f"'{name}' is a reserved variable name"
    return None


def validate_case(case: CaseData) -> list[str]:
    problems = []
    if not case.input_variables:
        problems.append("no input variables")
    if len(case.input_variables) > MAX_VARIABLES:
        problems.append(f"more than {MAX_VARIABLES} variables")
    for name, value in case.input_variables.items():
        issue = validate_variable_name(name)
        if issue:
            problems.append(issue)
        if len(value) > MAX_CELL_CHARS:
            problems.append(f"value of '{name}' is longer than {MAX_CELL_CHARS} characters")
    if case.expected_output is not None and len(case.expected_output) > MAX_CELL_CHARS:
        problems.append("expected output is too long")
    if len(case.category) > 100:
        problems.append("category is longer than 100 characters")
    return problems


def _read_text(path: Path) -> tuple[str | None, ImportIssue | None]:
    try:
        resolved = Path(path).expanduser().resolve()
        if not resolved.is_file():
            return None, ImportIssue(0, "File does not exist or is not a regular file.")
        if resolved.stat().st_size > MAX_FILE_BYTES:
            return None, ImportIssue(0, f"File is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB.")
        return resolved.read_bytes().decode("utf-8-sig"), None
    except UnicodeDecodeError:
        return None, ImportIssue(0, "File is not valid UTF-8 text.")
    except OSError as exc:
        return None, ImportIssue(0, f"File could not be read ({type(exc).__name__}).")


def _scalar(value: Any) -> str | None:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (str, int, float)):
        return str(value)
    return None


def parse_csv(path: Path) -> ImportReport:
    report = ImportReport()
    text, issue = _read_text(path)
    if issue:
        report.issues.append(issue)
        return report
    try:
        csv.field_size_limit(MAX_CELL_CHARS * 2)
        reader = csv.DictReader(io.StringIO(text, newline=""))
        headers = [h.strip() for h in (reader.fieldnames or []) if h is not None]
    except csv.Error as exc:
        report.issues.append(ImportIssue(0, f"CSV could not be parsed: {exc}"))
        return report
    if not headers:
        report.issues.append(ImportIssue(0, "CSV has no header row."))
        return report
    if len(set(headers)) != len(headers):
        report.issues.append(ImportIssue(0, "CSV header contains duplicate column names."))
        return report
    variable_columns = [h for h in headers if h not in RESERVED_COLUMNS]
    for name in variable_columns:
        problem = validate_variable_name(name)
        if problem:
            report.issues.append(ImportIssue(0, f"Column {problem}."))
    if not variable_columns:
        report.issues.append(ImportIssue(0, "CSV needs at least one input variable column."))
    if any(i.row == 0 for i in report.issues):
        return report
    try:
        for index, row in enumerate(reader, start=1):
            if index > MAX_ROWS:
                report.issues.append(ImportIssue(0, f"Only the first {MAX_ROWS} rows were read."))
                break
            if None in row:
                report.issues.append(ImportIssue(index, "row has more cells than the header"))
                continue
            variables = {k.strip(): restore(v) for k, v in row.items() if k and k.strip() in variable_columns and v not in (None, "")}
            metadata: dict[str, Any] = {}
            raw_meta = (row.get("metadata") or "").strip()
            if raw_meta:
                try:
                    parsed = json.loads(raw_meta)
                    if not isinstance(parsed, dict):
                        raise ValueError
                    metadata = parsed
                except (json.JSONDecodeError, ValueError):
                    report.issues.append(ImportIssue(index, "metadata is not a JSON object"))
                    continue
            expected = row.get("expected_output")
            case = CaseData(
                input_variables=variables,
                expected_output=restore(expected) if expected not in (None, "") else None,
                category=(row.get("category") or "").strip(),
                tags=[t.strip() for t in (row.get("tags") or "").split(";") if t.strip()],
                metadata=metadata,
            )
            problems = validate_case(case)
            if problems:
                report.issues.append(ImportIssue(index, "; ".join(problems)))
            else:
                report.cases.append(case)
    except csv.Error as exc:
        report.issues.append(ImportIssue(0, f"CSV could not be parsed: {exc}"))
    if not report.cases and not report.issues:
        report.issues.append(ImportIssue(0, "File contains no data rows."))
    return report


def parse_json(path: Path) -> ImportReport:
    report = ImportReport()
    text, issue = _read_text(path)
    if issue:
        report.issues.append(issue)
        return report
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, RecursionError) as exc:
        report.issues.append(ImportIssue(0, f"JSON could not be parsed: {type(exc).__name__}."))
        return report
    if isinstance(data, dict) and isinstance(data.get("cases"), list):
        data = data["cases"]
    if not isinstance(data, list):
        report.issues.append(ImportIssue(0, "JSON must be a list of cases or an object with a 'cases' list."))
        return report
    for index, item in enumerate(data, start=1):
        if index > MAX_ROWS:
            report.issues.append(ImportIssue(0, f"Only the first {MAX_ROWS} cases were read."))
            break
        if not isinstance(item, dict):
            report.issues.append(ImportIssue(index, "case is not an object"))
            continue
        source = item.get("input_variables") if isinstance(item.get("input_variables"), dict) else {
            k: v for k, v in item.items() if k not in RESERVED_COLUMNS and k != "input_variables"}
        variables: dict[str, str] = {}
        bad = None
        for name, value in source.items():
            text_value = _scalar(value)
            if text_value is None:
                bad = f"variable '{name}' must be a string, number or boolean"
                break
            variables[str(name)] = text_value
        if bad:
            report.issues.append(ImportIssue(index, bad))
            continue
        tags = item.get("tags", [])
        if isinstance(tags, str):
            tags = [t for t in tags.split(";")]
        if not isinstance(tags, list):
            report.issues.append(ImportIssue(index, "tags must be a list or a semicolon separated string"))
            continue
        meta = item.get("metadata", {})
        if not isinstance(meta, dict):
            report.issues.append(ImportIssue(index, "metadata must be an object"))
            continue
        expected = item.get("expected_output")
        case = CaseData(variables, _scalar(expected) if expected is not None else None,
                        str(item.get("category", "") or "").strip(), [str(t).strip() for t in tags if str(t).strip()], meta)
        problems = validate_case(case)
        if problems:
            report.issues.append(ImportIssue(index, "; ".join(problems)))
        else:
            report.cases.append(case)
    if not report.cases and not report.issues:
        report.issues.append(ImportIssue(0, "File contains no cases."))
    return report


def parse_file(path: Path) -> ImportReport:
    suffix = Path(path).suffix.lower()
    if suffix == ".csv":
        return parse_csv(path)
    if suffix == ".json":
        return parse_json(path)
    return ImportReport(issues=[ImportIssue(0, "Unsupported file type. Use .csv or .json.")])


def _atomic_write(path: Path, content: str) -> None:
    path = Path(path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".promptlab-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def export_json(cases: list[CaseData], path: Path) -> None:
    payload = [{"input_variables": c.input_variables, "expected_output": c.expected_output, "category": c.category,
                "tags": c.tags, "metadata": c.metadata} for c in cases]
    _atomic_write(path, json.dumps({"cases": payload}, ensure_ascii=False, indent=2))


def export_csv(cases: list[CaseData], path: Path) -> None:
    variables: list[str] = []
    for case in cases:
        for name in case.input_variables:
            if name not in variables:
                variables.append(name)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(variables + ["expected_output", "category", "tags", "metadata"])
    for case in cases:
        writer.writerow([neutralize(case.input_variables.get(v, "")) for v in variables]
                        + [neutralize(case.expected_output or ""), neutralize(case.category), ";".join(case.tags),
                           json.dumps(case.metadata, ensure_ascii=False) if case.metadata else ""])
    _atomic_write(path, buffer.getvalue())
