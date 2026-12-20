"""Evaluation data types. Pure Python and Pydantic."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

METHODS = ("rule", "reference", "llm_judge")
METHOD_LABELS = {"rule": "Rule-based", "reference": "Reference-based", "llm_judge": "LLM-as-a-judge"}


@dataclass(frozen=True)
class CriterionSpec:
    key: str
    name: str
    description: str
    weight: float
    min_score: float
    max_score: float
    method: str


class RuleSet(BaseModel):
    """Deterministic checks. Empty fields mean the check is not configured."""

    model_config = ConfigDict(extra="forbid")

    max_words: int | None = Field(default=None, ge=1)
    max_chars: int | None = Field(default=None, ge=1)
    non_empty: bool = True
    must_contain: list[str] = Field(default_factory=list)
    must_not_contain: list[str] = Field(default_factory=list)
    regex_must_match: list[str] = Field(default_factory=list)
    valid_json: bool = False
    required_json_keys: list[str] = Field(default_factory=list)

    @field_validator("must_contain", "must_not_contain", "regex_must_match", "required_json_keys")
    @classmethod
    def _clean(cls, values: list[str]) -> list[str]:
        return [v for v in (s.strip() for s in values) if v]


@dataclass
class EvalContext:
    response_text: str
    input_variables: dict[str, Any] = field(default_factory=dict)
    expected_output: str | None = None
    rules: RuleSet = field(default_factory=RuleSet)
    peer_responses: list[str] = field(default_factory=list)


class JudgeCriterionScore(BaseModel):
    model_config = ConfigDict(extra="ignore")

    criterion: str = Field(min_length=1, max_length=100)
    score: float
    explanation: str = Field(default="", max_length=4000)
    evidence: str = Field(default="", max_length=4000)


class JudgeResult(BaseModel):
    """Structured output required from the evaluator model."""

    model_config = ConfigDict(extra="ignore")

    criteria: list[JudgeCriterionScore] = Field(min_length=1)
    overall_score: float | None = None
    limitations: str = Field(default="", max_length=4000)


@dataclass
class CriterionResult:
    key: str
    name: str
    weight: float
    min_score: float
    max_score: float
    assessed: bool
    score: float | None = None
    explanation: str = ""
    evidence: str = ""
    reason: str = ""  # why it was not assessed

    def normalized(self) -> float | None:
        if not self.assessed or self.score is None:
            return None
        span = self.max_score - self.min_score
        return 0.0 if span <= 0 else max(0.0, min(1.0, (self.score - self.min_score) / span))

    def to_dict(self) -> dict[str, Any]:
        return {"key": self.key, "name": self.name, "weight": self.weight, "min": self.min_score,
                "max": self.max_score, "assessed": self.assessed, "score": self.score,
                "explanation": self.explanation, "evidence": self.evidence, "reason": self.reason}


@dataclass
class EvaluationOutcome:
    method: str
    status: str  # ok | invalid_output | error | not_assessed
    criteria: list[CriterionResult] = field(default_factory=list)
    overall_score: float | None = None  # 0..100
    reported_overall: float | None = None
    limitations: str = ""
    error_message: str | None = None
    is_ai_generated: bool = False
    evaluator_label: str | None = None
    evaluator_model_id: int | None = None

    @property
    def details(self) -> list[dict[str, Any]]:
        return [c.to_dict() for c in self.criteria]


def weighted_overall(results: list[CriterionResult]) -> float | None:
    """Weighted mean of normalized scores over assessed criteria, on a 0..100 scale."""
    total_weight = 0.0
    acc = 0.0
    for r in results:
        norm = r.normalized()
        if norm is None or r.weight <= 0:
            continue
        total_weight += r.weight
        acc += r.weight * norm
    return None if total_weight == 0 else round(100.0 * acc / total_weight, 2)
