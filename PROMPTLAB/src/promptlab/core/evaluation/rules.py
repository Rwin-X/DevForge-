"""Rule-based evaluation: deterministic checks only."""

from __future__ import annotations

import json
import re
from difflib import SequenceMatcher

from .schemas import CriterionResult, CriterionSpec, EvalContext, RuleSet

SUPPORTED = ("instruction_following", "conciseness", "consistency")


def word_count(text: str) -> int:
    return len(text.split())


def _scaled(spec: CriterionSpec, fraction: float) -> float:
    fraction = max(0.0, min(1.0, fraction))
    return round(spec.min_score + fraction * (spec.max_score - spec.min_score), 3)


def check_rules(text: str, rules: RuleSet) -> tuple[int, int, list[str]]:
    """Return (passed, total, failure descriptions) for every configured check except max_words."""
    passed = total = 0
    failures: list[str] = []

    def record(ok: bool, description: str) -> None:
        nonlocal passed, total
        total += 1
        if ok:
            passed += 1
        else:
            failures.append(description)

    if rules.non_empty:
        record(bool(text.strip()), "response is empty")
    if rules.max_chars is not None:
        record(len(text) <= rules.max_chars, f"length {len(text)} exceeds {rules.max_chars} characters")
    lowered = text.lower()
    for needle in rules.must_contain:
        record(needle.lower() in lowered, f"missing required text '{needle}'")
    for needle in rules.must_not_contain:
        record(needle.lower() not in lowered, f"contains forbidden text '{needle}'")
    for pattern in rules.regex_must_match:
        try:
            ok = re.search(pattern, text, re.MULTILINE) is not None
        except re.error:
            record(False, f"invalid regex '{pattern}'")
            continue
        record(ok, f"does not match pattern '{pattern}'")
    parsed = None
    if rules.valid_json or rules.required_json_keys:
        try:
            parsed = json.loads(_strip_fence(text))
            valid = True
        except (json.JSONDecodeError, ValueError):
            valid = False
        record(valid, "response is not valid JSON")
        if rules.required_json_keys:
            for key in rules.required_json_keys:
                record(isinstance(parsed, dict) and key in parsed, f"JSON key '{key}' is missing")
    return passed, total, failures


def _strip_fence(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```[a-zA-Z0-9]*\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    return stripped


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a.split(), b.split()).ratio()


def evaluate_rules(spec: CriterionSpec, ctx: EvalContext) -> CriterionResult:
    base = dict(key=spec.key, name=spec.name, weight=spec.weight, min_score=spec.min_score, max_score=spec.max_score)
    text = ctx.response_text
    if spec.key == "instruction_following":
        passed, total, failures = check_rules(text, ctx.rules)
        configured = total - (1 if ctx.rules.non_empty else 0)
        if configured <= 0:
            return CriterionResult(**base, assessed=False, reason="No rules configured for this experiment.")
        return CriterionResult(**base, assessed=True, score=_scaled(spec, passed / total),
                               explanation=f"{passed} of {total} rule checks passed.",
                               evidence="; ".join(failures) if failures else "All configured checks passed.")
    if spec.key == "conciseness":
        limit = ctx.rules.max_words
        if limit is None:
            return CriterionResult(**base, assessed=False, reason="No maximum word count configured.")
        words = word_count(text)
        fraction = 1.0 if words <= limit else max(0.0, 1.0 - (words - limit) / limit)
        return CriterionResult(**base, assessed=True, score=_scaled(spec, fraction),
                               explanation=f"{words} words against a limit of {limit}.",
                               evidence="Score falls linearly to the minimum at twice the limit.")
    if spec.key == "consistency":
        if not ctx.peer_responses:
            return CriterionResult(**base, assessed=False, reason="Needs at least two repeats of the same input.")
        sims = [similarity(text, peer) for peer in ctx.peer_responses]
        mean = sum(sims) / len(sims)
        return CriterionResult(**base, assessed=True, score=_scaled(spec, mean),
                               explanation=f"Mean word-sequence similarity to {len(sims)} other run(s): {mean:.2f}.",
                               evidence="Lexical similarity, not semantic agreement.")
    return CriterionResult(**base, assessed=False, reason="Not measurable by deterministic rules.")


RULE_LIMITATIONS = ("Rule-based checks are deterministic but measure only what the configured rules encode; "
                    "they do not judge meaning or factual truth.")
