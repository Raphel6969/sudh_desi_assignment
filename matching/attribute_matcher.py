"""Explicit hard compatibility checks for product attributes."""

from __future__ import annotations

from core.attributes import CanonicalProduct
from core.taxonomy import Compatibility, resolve_category
from matching.results import Candidate, StrategyResult


def match_attributes(incoming: CanonicalProduct, candidate: Candidate, *, category_aliases=None) -> StrategyResult:
    product = candidate.product
    category = resolve_category(
        incoming.category,
        product.category,
        product.subcategory,
        aliases=category_aliases,
    )
    reasons: list[str] = []
    hard_conflicts: list[str] = []

    if category.status is Compatibility.CONFLICT:
        hard_conflicts.append("category_conflict")
    elif category.status is Compatibility.UNKNOWN:
        reasons.append("category_unknown")
    else:
        reasons.append("category_compatible")

    if incoming.size is None or product.size is None:
        reasons.append("size_unknown")
    elif incoming.size.dimension != product.size.dimension:
        hard_conflicts.append("incompatible_unit_dimensions")
    elif not incoming.size.overlaps(product.size):
        hard_conflicts.append("size_mismatch")
    else:
        reasons.append("size_compatible")

    if incoming.brand and product.brand:
        if incoming.brand.casefold().strip() != product.brand.casefold().strip():
            hard_conflicts.append("brand_conflict")
        else:
            reasons.append("brand_compatible")
    else:
        reasons.append("brand_unknown")

    compatible = not hard_conflicts
    score = 100.0 * len([item for item in reasons if item.endswith("compatible")]) / max(
        1, len(reasons) + len(hard_conflicts)
    )
    return StrategyResult(
        "attributes",
        "SUCCESS",
        product.source_id,
        score,
        {
            "compatible": compatible,
            "reasons": reasons,
            "hard_conflicts": hard_conflicts,
            "category_status": category.status.value,
            "category_reason": category.reason,
        },
        "; ".join(hard_conflicts) if hard_conflicts else None,
    )
