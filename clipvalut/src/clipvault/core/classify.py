"""Lightweight, dependency-free guesses about clipboard content, used only
to pick a display icon / filter — never for anything security sensitive."""

from __future__ import annotations

import re
from enum import Enum


class ContentKind(Enum):
    URL = "url"
    EMAIL = "email"
    CODE = "code"
    PATH = "path"
    MULTILINE = "multiline"
    TEXT = "text"


_URL_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://\S+$")
_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_PATH_RE = re.compile(r"^(/[^\s/]+)+/?$|^[A-Za-z]:\\(?:[^\s\\]+\\?)+$")
_CODE_HINTS = re.compile(
    r"\b(def |function |class |import |const |let |var |return |=>|{\s*$|};?\s*$)"
)


def classify(text: str) -> ContentKind:
    stripped = text.strip()
    if not stripped:
        return ContentKind.TEXT

    if "\n" not in stripped:
        if _URL_RE.match(stripped):
            return ContentKind.URL
        if _EMAIL_RE.match(stripped):
            return ContentKind.EMAIL
        if _PATH_RE.match(stripped):
            return ContentKind.PATH
        return ContentKind.TEXT

    sample_lines = stripped.splitlines()[:20]
    code_hits = sum(1 for line in sample_lines if _CODE_HINTS.search(line))
    if code_hits >= 2:
        return ContentKind.CODE

    return ContentKind.MULTILINE
