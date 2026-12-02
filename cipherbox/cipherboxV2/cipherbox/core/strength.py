"""Password strength estimate. Uses zxcvbn when available, otherwise a basic estimate.

The estimate is a heuristic. It is useful for rejecting weak and common passwords, but
it cannot prove that a password is safe.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

LABELS = ("Very weak", "Weak", "Fair", "Good", "Strong")
REQUIRED_SCORE = 3  # about 10^8 guesses or more
MAX_LENGTH = 72  # zxcvbn limit; a longer password is judged by its first 72 characters
_CONTEXT = ("cipherbox",)


@dataclass(frozen=True)
class Strength:
    score: int  # 0..4
    label: str
    warning: str
    suggestion: str
    guesses_log10: float

    @property
    def acceptable(self) -> bool:
        return self.score >= REQUIRED_SCORE


def _score_from_guesses(log10: float) -> int:
    for score, limit in enumerate((3, 6, 8, 10)):
        if log10 < limit:
            return score
    return 4


def _basic(password: str) -> Strength:
    pool = 0
    if any(c.islower() for c in password):
        pool += 26
    if any(c.isupper() for c in password):
        pool += 26
    if any(c.isdigit() for c in password):
        pool += 10
    if any(not c.isalnum() for c in password):
        pool += 33
    distinct = len(set(password))
    effective = min(len(password), distinct * 2)  # repeated characters add little
    log10 = effective * math.log10(pool) if pool else 0.0
    score = _score_from_guesses(log10)
    return Strength(score, LABELS[score], "", "Use a longer passphrase of several words.", log10)


def assess(password: str) -> Strength:
    if not password:
        return Strength(0, "", "", "", 0.0)
    sample = password[:MAX_LENGTH]
    try:
        from zxcvbn import zxcvbn
    except ImportError:
        return _basic(sample)
    result = zxcvbn(sample, user_inputs=list(_CONTEXT))
    feedback = result.get("feedback") or {}
    suggestions = feedback.get("suggestions") or []
    score = int(result["score"])
    return Strength(
        score=score,
        label=LABELS[score],
        warning=str(feedback.get("warning") or ""),
        suggestion=str(suggestions[0]) if suggestions else "",
        guesses_log10=float(result.get("guesses_log10", 0.0)),
    )
