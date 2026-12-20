"""Reference-based evaluation: lexical comparison with a user-provided expected answer."""

from __future__ import annotations

import re
from collections import Counter

from .schemas import CriterionResult, CriterionSpec, EvalContext

SUPPORTED = ("accuracy", "completeness", "conciseness")
_TOKEN_RE = re.compile(r"\w+", re.UNICODE)


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def overlap(response: str, expected: str) -> tuple[float, float, float]:
    """(precision, recall, f1) of bag-of-words overlap."""
    r_tokens, e_tokens = tokenize(response), tokenize(expected)
    if not r_tokens or not e_tokens:
        return 0.0, 0.0, 0.0
    common = sum((Counter(r_tokens) & Counter(e_tokens)).values())
    if common == 0:
        return 0.0, 0.0, 0.0
    precision, recall = common / len(r_tokens), common / len(e_tokens)
    return precision, recall, 2 * precision * recall / (precision + recall)


def _scaled(spec: CriterionSpec, fraction: float) -> float:
    return round(spec.min_score + max(0.0, min(1.0, fraction)) * (spec.max_score - spec.min_score), 3)


def evaluate_reference(spec: CriterionSpec, ctx: EvalContext) -> CriterionResult:
    base = dict(key=spec.key, name=spec.name, weight=spec.weight, min_score=spec.min_score, max_score=spec.max_score)
    expected = (ctx.expected_output or "").strip()
    if spec.key not in SUPPORTED:
        return CriterionResult(**base, assessed=False, reason="Not measurable against a reference answer.")
    if not expected:
        return CriterionResult(**base, assessed=False, reason="No expected answer for this input.")
    precision, recall, f1 = overlap(ctx.response_text, expected)
    if spec.key == "accuracy":
        exact = tokenize(ctx.response_text) == tokenize(expected)
        value = 1.0 if exact else f1
        return CriterionResult(**base, assessed=True, score=_scaled(spec, value),
                               explanation=f"Token F1 against the expected answer: {f1:.2f}" + (" (exact match)." if exact else "."),
                               evidence=f"precision {precision:.2f}, recall {recall:.2f}")
    if spec.key == "completeness":
        return CriterionResult(**base, assessed=True, score=_scaled(spec, recall),
                               explanation=f"Share of expected words present in the response: {recall:.2f}.",
                               evidence=f"precision {precision:.2f}")
    ratio = len(tokenize(ctx.response_text)) / max(1, len(tokenize(expected)))
    fraction = 1.0 if ratio <= 1.5 else max(0.0, 1.0 - (ratio - 1.5) / 2.5)
    return CriterionResult(**base, assessed=True, score=_scaled(spec, fraction),
                           explanation=f"Response is {ratio:.2f}x the length of the expected answer.",
                           evidence="Full score up to 1.5x; falls to the minimum at 4x.")


REFERENCE_LIMITATIONS = ("Reference-based scores measure lexical overlap with the expected answer. A correct "
                         "paraphrase can score low and a wrong answer that reuses the same words can score high.")
