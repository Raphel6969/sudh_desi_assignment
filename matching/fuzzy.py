"""Fuzzy name scores with RapidFuzz and a standard-library fallback."""

from __future__ import annotations

from difflib import SequenceMatcher
from typing import Callable

from core.attributes import CanonicalProduct
from core.normalization import normalize_name, token_sort_key
from matching.results import Candidate, StrategyResult

try:
    from rapidfuzz import fuzz as _rapidfuzz
except ImportError:  # Use a clearly reported fallback in minimal environments.
    _rapidfuzz = None


def _fallback_ratio(left: str, right: str) -> float:
    return SequenceMatcher(None, left, right).ratio() * 100


def score_names(left: str, right: str) -> dict[str, float]:
    """Return the four configured name similarity signals on a 0–100 scale."""

    a = normalize_name(left)
    b = normalize_name(right)
    if _rapidfuzz is not None:
        return {
            "ratio": float(_rapidfuzz.ratio(a, b)),
            "weighted_ratio": float(_rapidfuzz.WRatio(a, b)),
            "token_sort_ratio": float(_rapidfuzz.token_sort_ratio(a, b)),
            "token_set_ratio": float(_rapidfuzz.token_set_ratio(a, b)),
        }

    a_sorted = token_sort_key(a)
    b_sorted = token_sort_key(b)
    a_set = " ".join(sorted(set(a.split())))
    b_set = " ".join(sorted(set(b.split())))
    ratio = _fallback_ratio(a, b)
    return {
        "ratio": ratio,
        "weighted_ratio": ratio,
        "token_sort_ratio": _fallback_ratio(a_sorted, b_sorted),
        "token_set_ratio": _fallback_ratio(a_set, b_set),
    }


def match_fuzzy(incoming: CanonicalProduct, candidates: list[Candidate]) -> list[StrategyResult]:
    """Score each bounded candidate with parent and variant names."""

    results: list[StrategyResult] = []
    for candidate in candidates:
        product = candidate.product
        parent_scores = score_names(incoming.base_name, product.parent_name)
        variant_score: float | None = None
        if incoming.size and product.size:
            variant_score = 100.0 if incoming.size.overlaps(product.size) else 0.0
        name_score = max(parent_scores.values())
        combined = (
            0.8 * name_score + 0.2 * variant_score
            if variant_score is not None
            else name_score
        )
        results.append(
            StrategyResult(
                "fuzzy",
                "SUCCESS" if _rapidfuzz is not None else "UNAVAILABLE",
                product.source_id,
                combined,
                {
                    "name_scores": parent_scores,
                    "variant_score": variant_score,
                    "engine": "rapidfuzz" if _rapidfuzz is not None else "difflib_fallback",
                    "candidate_reasons": candidate.reasons,
                },
            )
        )
    return sorted(results, key=lambda result: result.score or 0, reverse=True)
