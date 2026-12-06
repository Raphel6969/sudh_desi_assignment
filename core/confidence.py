"""Central confidence aggregation and conservative update classification."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Mapping


DEFAULT_WEIGHTS: dict[str, float] = {
    "name": 0.35,
    "semantic": 0.25,
    "category": 0.15,
    "variant": 0.20,
    "other": 0.05,
}


class Decision(str, Enum):
    HIGH_CONFIDENCE = "high_confidence"
    MANUAL_REVIEW = "manual_review"
    UNMATCHED = "unmatched"


@dataclass(frozen=True)
class ConfidenceResult:
    score: float | None
    evidence_coverage: float
    decision: Decision
    auto_update_eligible: bool
    reasons: tuple[str, ...]


def classify_match(
    signals: Mapping[str, float | None],
    *,
    candidate_margin: float | None,
    critical_attributes_compatible: bool,
    identifier_conflict: bool = False,
    incoming_values_valid: bool = True,
    stock_conversion_valid: bool = True,
    weights: Mapping[str, float] | None = None,
    high_threshold: float = 95.0,
    review_threshold: float = 80.0,
    minimum_evidence_coverage: float = 0.60,
    minimum_margin: float = 8.0,
) -> ConfidenceResult:
    """Score available evidence without treating missing signals as matches."""

    active_weights = dict(weights or DEFAULT_WEIGHTS)
    if any(value < 0 for value in active_weights.values()) or sum(active_weights.values()) <= 0:
        raise ValueError("Confidence weights must be nonnegative with a positive total.")
    present = {
        name: float(value)
        for name, value in signals.items()
        if name in active_weights and value is not None
    }
    if any(value < 0 or value > 100 for value in present.values()):
        raise ValueError("Signal scores must be between 0 and 100.")

    total_weight = sum(active_weights.values())
    used_weight = sum(active_weights[name] for name in present)
    coverage = used_weight / total_weight
    score = (
        sum(active_weights[name] * value for name, value in present.items()) / used_weight
        if used_weight
        else None
    )

    reasons: list[str] = []
    if score is None:
        decision = Decision.UNMATCHED
        reasons.append("no matching evidence was available")
    elif coverage < minimum_evidence_coverage:
        decision = Decision.MANUAL_REVIEW
        reasons.append("available evidence coverage is below the required minimum")
    elif score >= high_threshold:
        decision = Decision.HIGH_CONFIDENCE
    elif score >= review_threshold:
        decision = Decision.MANUAL_REVIEW
        reasons.append("score falls within the manual-review band")
    else:
        decision = Decision.UNMATCHED
        reasons.append("best candidate score is below the manual-review threshold")

    if identifier_conflict:
        reasons.append("identifier conflict")
    if not critical_attributes_compatible:
        reasons.append("critical attributes are incompatible or unresolved")
    if candidate_margin is None or candidate_margin < minimum_margin:
        reasons.append("candidate margin is missing or below the required minimum")
    if not incoming_values_valid:
        reasons.append("incoming source prices or quantities failed validation")
    if not stock_conversion_valid:
        reasons.append("candidate stock conversion could not be verified")

    auto_eligible = (
        decision is Decision.HIGH_CONFIDENCE
        and not identifier_conflict
        and critical_attributes_compatible
        and candidate_margin is not None
        and candidate_margin >= minimum_margin
        and incoming_values_valid
        and stock_conversion_valid
    )
    if decision is Decision.HIGH_CONFIDENCE and not auto_eligible:
        reasons.append("high score does not satisfy every automatic-update gate")

    return ConfidenceResult(score, coverage, decision, auto_eligible, tuple(reasons))
