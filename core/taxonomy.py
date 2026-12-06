"""Configurable, explicit farmer-to-catalogue category resolution."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from core.normalization import normalize_name


class Compatibility(str, Enum):
    COMPATIBLE = "compatible"
    UNKNOWN = "unknown"
    CONFLICT = "conflict"


@dataclass(frozen=True)
class CategoryResolution:
    status: Compatibility
    catalogue_category: str | None
    catalogue_subcategory: str | None
    reason: str


# Parent-only aliases do not establish compatibility with a populated catalogue
# subcategory. Such candidates remain available for review, but cannot pass the
# critical taxonomy gate until a product-specific mapping is supplied.
DEFAULT_CATEGORY_ALIASES: dict[str, tuple[str, str | None]] = {
    "vegetables": ("Veggies & Fruits", None),
    "leafy vegetables": ("Veggies & Fruits", "Leafy Vegetables"),
    "salads": ("Veggies & Fruits", "Salads"),
    "fruits": ("Veggies & Fruits", "Fruits"),
}


def resolve_category(
    farmer_category: str | None,
    catalogue_category: str | None = None,
    catalogue_subcategory: str | None = None,
    *,
    aliases: dict[str, tuple[str, str | None] | dict[str, str | None]] | None = None,
) -> CategoryResolution:
    """Resolve a supplier category against one catalogue candidate."""

    normalized_supplier = normalize_name(farmer_category)
    mapping = aliases if aliases is not None else DEFAULT_CATEGORY_ALIASES
    normalized_aliases: dict[str, tuple[str, str | None]] = {}
    for key, value in mapping.items():
        if isinstance(value, dict):
            category = value.get("category")
            subcategory = value.get("subcategory")
            if not category:
                continue
            normalized_aliases[normalize_name(key)] = (str(category), subcategory)
        else:
            normalized_aliases[normalize_name(key)] = value
    if not normalized_supplier or normalized_supplier not in normalized_aliases:
        return CategoryResolution(
            Compatibility.UNKNOWN,
            None,
            None,
            "Supplier category is missing or has no configured alias.",
        )

    expected_category, expected_subcategory = normalized_aliases[normalized_supplier]
    if catalogue_category is None or not str(catalogue_category).strip():
        return CategoryResolution(
            Compatibility.UNKNOWN,
            expected_category,
            expected_subcategory,
            "Candidate catalogue category is missing.",
        )

    if normalize_name(catalogue_category) != normalize_name(expected_category):
        return CategoryResolution(
            Compatibility.CONFLICT,
            expected_category,
            expected_subcategory,
            f"Expected catalogue category {expected_category!r}; found {catalogue_category!r}.",
        )

    if expected_subcategory:
        if catalogue_subcategory is None or not str(catalogue_subcategory).strip():
            return CategoryResolution(
                Compatibility.UNKNOWN,
                expected_category,
                expected_subcategory,
                f"Expected subcategory {expected_subcategory!r}, but the catalogue subcategory is missing.",
            )
        if normalize_name(catalogue_subcategory) != normalize_name(expected_subcategory):
            return CategoryResolution(
                Compatibility.CONFLICT,
                expected_category,
                expected_subcategory,
                f"Expected subcategory {expected_subcategory!r}; found {catalogue_subcategory!r}.",
            )

    if (
        expected_subcategory is None
        and catalogue_subcategory is not None
        and str(catalogue_subcategory).strip()
    ):
        return CategoryResolution(
            Compatibility.UNKNOWN,
            expected_category,
            None,
            "Parent category matches, but the supplier category does not verify "
            f"catalogue subcategory {catalogue_subcategory!r}.",
        )

    return CategoryResolution(
        Compatibility.COMPATIBLE,
        expected_category,
        expected_subcategory,
        "Supplier category is compatible with the configured catalogue category.",
    )
