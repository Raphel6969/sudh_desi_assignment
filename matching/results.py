"""Structured evidence shared by matching strategies."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from core.attributes import CanonicalProduct


@dataclass(frozen=True)
class StrategyResult:
    strategy: str
    state: str
    candidate_id: str | None = None
    score: float | None = None
    evidence: dict[str, Any] = field(default_factory=dict)
    reason: str | None = None


@dataclass(frozen=True)
class Candidate:
    product: CanonicalProduct
    reasons: tuple[str, ...]
    blocking_score: float
