"""High-recall, bounded candidate generation for incoming products."""

from __future__ import annotations

from collections import defaultdict

from core.attributes import CanonicalProduct
from core.normalization import normalize_name
from core.taxonomy import Compatibility, DEFAULT_CATEGORY_ALIASES, resolve_category
from matching.results import Candidate


DEFAULT_MAX_CANDIDATES = 50


class CandidateIndex:
    """Small in-memory inverted index for category and normalized name tokens."""

    def __init__(self, products: list[CanonicalProduct]) -> None:
        self.products = list(products)
        self.by_category: dict[str, list[CanonicalProduct]] = defaultdict(list)
        self.by_subcategory: dict[str, list[CanonicalProduct]] = defaultdict(list)
        self.by_token: dict[str, list[CanonicalProduct]] = defaultdict(list)
        self.by_source_id = {product.source_id: product for product in products}
        self.position_by_id = {product.source_id: index for index, product in enumerate(products)}
        for product in products:
            if product.category:
                self.by_category[normalize_name(product.category)].append(product)
            if product.subcategory:
                self.by_subcategory[normalize_name(product.subcategory)].append(product)
            for token in _tokens(product):
                self.by_token[token].append(product)

    def retrieve(
        self,
        incoming: CanonicalProduct,
        *,
        category_aliases=None,
    ) -> list[CanonicalProduct]:
        selected_ids: set[str] = set()
        for token in _tokens(incoming):
            selected_ids.update(product.source_id for product in self.by_token.get(token, []))

        mapping = category_aliases if category_aliases is not None else DEFAULT_CATEGORY_ALIASES
        normalized_mapping = {normalize_name(key): value for key, value in mapping.items()}
        category_value = normalized_mapping.get(normalize_name(incoming.category))
        if isinstance(category_value, dict):
            expected_category = category_value.get("category")
            expected_subcategory = category_value.get("subcategory")
        elif category_value:
            expected_category, expected_subcategory = category_value
        else:
            expected_category = expected_subcategory = None
        if expected_category:
            category_rows = self.by_category.get(normalize_name(expected_category), [])
            if expected_subcategory:
                allowed_subcategory = normalize_name(expected_subcategory)
                category_rows = [
                    product for product in category_rows
                    if normalize_name(product.subcategory) == allowed_subcategory
                ]
            selected_ids.update(product.source_id for product in category_rows)

        return [
            self.by_source_id[source_id]
            for source_id in sorted(selected_ids, key=self.position_by_id.__getitem__)
        ]


def _tokens(product: CanonicalProduct) -> set[str]:
    identity = normalize_name(f"{product.base_name} {product.child_variant}")
    return {token for token in identity.split() if len(token) > 1}


def generate_candidates(
    incoming: CanonicalProduct,
    catalogue: list[CanonicalProduct] | CandidateIndex,
    *,
    max_candidates: int = DEFAULT_MAX_CANDIDATES,
    category_aliases=None,
) -> list[Candidate]:
    """Rank plausible rows with category, token, and variant compatibility.

    Known category conflicts are filtered. Unknown category or size data never
    acts as a rejection. For this small dataset the configurable cap favors
    recall over aggressive blocking.
    """

    if max_candidates < 1:
        raise ValueError("max_candidates must be positive")

    index = catalogue if isinstance(catalogue, CandidateIndex) else CandidateIndex(catalogue)
    incoming_tokens = _tokens(incoming)
    candidate_pool = index.retrieve(incoming, category_aliases=category_aliases)
    ranked: list[Candidate] = []
    for product in candidate_pool:
        category = resolve_category(
            incoming.category,
            product.category,
            product.subcategory,
            aliases=category_aliases,
        )
        if category.status is Compatibility.CONFLICT:
            continue

        reasons: list[str] = []
        overlap = incoming_tokens & _tokens(product)
        if overlap:
            reasons.append("shared_name_tokens:" + ",".join(sorted(overlap)))
        if category.status is Compatibility.COMPATIBLE:
            reasons.append("category_compatible")
        elif category.status is Compatibility.UNKNOWN:
            reasons.append("category_unknown")

        if incoming.size and product.size:
            if incoming.size.dimension == product.size.dimension:
                if incoming.size.overlaps(product.size):
                    reasons.append("size_compatible")
                else:
                    # Size mismatch is evidence, not a hard block: catalogue
                    # quantity may describe stock units rather than packaging.
                    reasons.append("size_differs")
            else:
                reasons.append("unit_dimension_conflict")

        score = len(overlap) * 2.0
        if "category_compatible" in reasons:
            score += 3.0
        if "size_compatible" in reasons:
            score += 2.0
        if "size_differs" in reasons or "unit_dimension_conflict" in reasons:
            score -= 1.0
        ranked.append(Candidate(product, tuple(reasons), score))

    ranked.sort(key=lambda item: (-item.blocking_score, item.product.source_id))
    return ranked[:max_candidates]
