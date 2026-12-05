"""Validated identifier and exact canonical identity matching."""

from __future__ import annotations

from collections import Counter, defaultdict

from core.attributes import CanonicalProduct
from core.normalization import normalize_name
from matching.results import StrategyResult


def identifier_index(catalogue: list[CanonicalProduct]) -> dict[str, list[CanonicalProduct]]:
    """Index item codes without assuming that duplicated codes are unique."""

    index: dict[str, list[CanonicalProduct]] = defaultdict(list)
    for product in catalogue:
        if product.item_code:
            index[product.item_code.strip()].append(product)
    return dict(index)


def match_exact(
    incoming: CanonicalProduct,
    catalogue: list[CanonicalProduct],
    *,
    incoming_item_code: str | None = None,
) -> StrategyResult:
    """Return exact evidence or an explicit identifier collision/no-match."""

    if incoming_item_code:
        matches = identifier_index(catalogue).get(incoming_item_code.strip(), [])
        if len(matches) == 1:
            return StrategyResult(
                "exact",
                "SUCCESS",
                matches[0].source_id,
                100.0,
                {"identifier": incoming_item_code, "kind": "unique_item_code"},
            )
        if len(matches) > 1:
            return StrategyResult(
                "exact",
                "SUCCESS",
                None,
                None,
                {"identifier": incoming_item_code, "kind": "duplicate_item_code", "candidate_ids": [p.source_id for p in matches]},
                "Identifier is not unique in the catalogue.",
            )

    incoming_name = normalize_name(incoming.base_name)
    incoming_variant = normalize_name(incoming.child_variant)
    exact_matches = [
        product
        for product in catalogue
        if normalize_name(product.parent_name) == incoming_name
        and (not incoming_variant or normalize_name(product.child_variant) == incoming_variant)
    ]
    if len(exact_matches) == 1:
        return StrategyResult(
            "exact",
            "SUCCESS",
            exact_matches[0].source_id,
            100.0,
            {"kind": "exact_normalized_identity"},
        )
    if len(exact_matches) > 1:
        return StrategyResult(
            "exact",
            "SUCCESS",
            None,
            None,
            {"kind": "identity_collision", "candidate_ids": [p.source_id for p in exact_matches]},
            "Exact parent identity has multiple catalogue variants.",
        )
    return StrategyResult("exact", "NO_MATCH", reason="No unique exact identity was found.")
