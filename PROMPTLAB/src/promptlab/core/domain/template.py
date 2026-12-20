"""Prompt sections, variable detection, validation and rendering. Pure Python.

Rendering is a single pass: substituted values are never scanned again, so a value that
contains `{{other}}` cannot expand into another variable. Only variables passed explicitly
are available; there is no access to the environment or to credentials, and variable names
that look like secrets are refused.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from pydantic import BaseModel, ConfigDict, Field

SECTION_KEYS: tuple[str, ...] = (
    "system", "developer", "user_template", "context", "constraints", "output_format", "examples",
)
SECTION_LABELS: dict[str, str] = {
    "system": "System Instructions",
    "developer": "Developer Instructions",
    "user_template": "User Template",
    "context": "Context",
    "constraints": "Constraints",
    "output_format": "Expected Output Format",
    "examples": "Examples",
}
MAX_SECTION_CHARS = 100_000

VARIABLE_RE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")
_PLACEHOLDER_LIKE_RE = re.compile(r"\{\{(.*?)\}\}", re.DOTALL)
_RESERVED_FRAGMENTS = ("api_key", "apikey", "secret", "password", "passwd", "token", "credential")


class PromptSections(BaseModel):
    """Structured prompt content. Every section is optional text."""

    model_config = ConfigDict(extra="forbid")

    system: str = Field(default="", max_length=MAX_SECTION_CHARS)
    developer: str = Field(default="", max_length=MAX_SECTION_CHARS)
    user_template: str = Field(default="", max_length=MAX_SECTION_CHARS)
    context: str = Field(default="", max_length=MAX_SECTION_CHARS)
    constraints: str = Field(default="", max_length=MAX_SECTION_CHARS)
    output_format: str = Field(default="", max_length=MAX_SECTION_CHARS)
    examples: str = Field(default="", max_length=MAX_SECTION_CHARS)

    def as_dict(self) -> dict[str, str]:
        return {key: getattr(self, key) for key in SECTION_KEYS}

    def is_empty(self) -> bool:
        return not any(v.strip() for v in self.as_dict().values())


def sections_from_dict(data: dict | None) -> PromptSections:
    """Lenient loader for stored JSON: unknown keys are dropped, non-strings become empty."""
    data = data or {}
    clean = {k: (data.get(k) if isinstance(data.get(k), str) else "") for k in SECTION_KEYS}
    return PromptSections(**clean)


def normalize_text(text: str) -> str:
    """Normalize line endings and trailing whitespace; used for change detection only."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(line.rstrip() for line in lines).strip()


def content_hash(sections: PromptSections) -> str:
    """Hash of normalized content. Whitespace-only edits produce the same hash."""
    payload = "\x1f".join(f"{k}={normalize_text(getattr(sections, k))}" for k in SECTION_KEYS)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def is_reserved_name(name: str) -> bool:
    lowered = name.lower()
    return any(fragment in lowered for fragment in _RESERVED_FRAGMENTS)


def find_variables(text: str) -> list[str]:
    """Variable names in order of first appearance, without duplicates."""
    seen: dict[str, None] = {}
    for match in VARIABLE_RE.finditer(text):
        seen.setdefault(match.group(1), None)
    return list(seen)


def sections_variables(sections: PromptSections) -> list[str]:
    seen: dict[str, None] = {}
    for key in SECTION_KEYS:
        for name in find_variables(getattr(sections, key)):
            seen.setdefault(name, None)
    return list(seen)


def malformed_placeholders(text: str) -> list[str]:
    """Placeholders such as '{{ user input }}' that look like variables but are not valid."""
    bad = []
    for match in _PLACEHOLDER_LIKE_RE.finditer(text):
        if not VARIABLE_RE.fullmatch(match.group(0)):
            bad.append(match.group(0))
    return bad


@dataclass
class VariableReport:
    variables: list[str]
    missing: list[str] = field(default_factory=list)
    unused: list[str] = field(default_factory=list)
    reserved: list[str] = field(default_factory=list)
    malformed: list[str] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return bool(self.missing or self.reserved or self.malformed)

    def messages(self) -> list[str]:
        out: list[str] = []
        if self.missing:
            out.append("Missing values for: " + ", ".join(self.missing))
        if self.reserved:
            out.append("Reserved variable names are not allowed: " + ", ".join(self.reserved))
        if self.malformed:
            out.append("Malformed placeholders: " + ", ".join(self.malformed))
        if self.unused:
            out.append("Provided but not used: " + ", ".join(self.unused))
        return out


def validate_variables(sections: PromptSections, values: dict[str, str] | None = None) -> VariableReport:
    values = values or {}
    names = sections_variables(sections)
    reserved = [n for n in names if is_reserved_name(n)]
    malformed: list[str] = []
    for key in SECTION_KEYS:
        malformed.extend(malformed_placeholders(getattr(sections, key)))
    missing = [n for n in names if n not in reserved and not str(values.get(n, "")).strip()]
    unused = [k for k in values if k not in names]
    return VariableReport(variables=names, missing=missing, unused=unused, reserved=reserved, malformed=malformed)


class MissingVariablesError(ValueError):
    def __init__(self, missing: list[str]) -> None:
        super().__init__("Missing values for: " + ", ".join(missing))
        self.missing = missing


@dataclass
class RenderedPrompt:
    system: str
    user: str
    missing: list[str]

    def as_text(self) -> str:
        """Single text form stored with each experiment run."""
        return f"[system]\n{self.system}\n\n[user]\n{self.user}"


def substitute(text: str, values: dict[str, str], skip: set[str] | None = None) -> tuple[str, list[str]]:
    """Single-pass substitution. Returns the new text and the names left unresolved."""
    skip = skip or set()
    unresolved: list[str] = []

    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        if name in skip or name not in values or not str(values[name]).strip():
            unresolved.append(name)
            return match.group(0)
        return str(values[name])

    return VARIABLE_RE.sub(replace, text), unresolved


def render(sections: PromptSections, values: dict[str, str] | None = None, *, strict: bool = False) -> RenderedPrompt:
    """Compose system and user messages.

    system = System Instructions + Developer Instructions.
    user   = Context, User Template, Constraints, Expected Output Format, Examples; every
             non-empty section after the template carries a short heading.
    """
    values = {k: str(v) for k, v in (values or {}).items()}
    reserved = {n for n in sections_variables(sections) if is_reserved_name(n)}
    missing: dict[str, None] = {}

    def fill(text: str) -> str:
        out, unresolved = substitute(text, values, skip=reserved)
        for name in unresolved:
            missing.setdefault(name, None)
        return out.strip()

    system_parts = [fill(sections.system), fill(sections.developer)]
    user_parts = []
    context = fill(sections.context)
    if context:
        user_parts.append(f"Context:\n{context}")
    template = fill(sections.user_template)
    if template:
        user_parts.append(template)
    for label, text in (("Constraints", sections.constraints), ("Expected output format", sections.output_format),
                        ("Examples", sections.examples)):
        filled = fill(text)
        if filled:
            user_parts.append(f"{label}:\n{filled}")
    if strict and missing:
        raise MissingVariablesError(list(missing))
    return RenderedPrompt(
        system="\n\n".join(p for p in system_parts if p),
        user="\n\n".join(user_parts),
        missing=list(missing),
    )
