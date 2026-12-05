"""Quantity validation for delivered quantities and catalogue stock units."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from core.attributes import CanonicalProduct
from core.normalization import IncompatibleUnitsError, normalize_measurement


@dataclass(frozen=True)
class StockIncrement:
    valid: bool
    increment: float | None
    reason: str
    delivered_in_base_units: float | None = None
    expected_pack_count: float | None = None


def validate_stock_increment(
    record: dict[str, Any],
    catalogue_product: CanonicalProduct,
    *,
    tolerance: float = 1e-6,
) -> StockIncrement:
    """Validate pack arithmetic and ensure the pack matches the catalogue unit."""

    delivered = record.get("Delivered Qnty")
    pack_size = record.get("Pack Size")
    count = record.get("Count of Pack")
    unit = record.get("Unit")
    for label, value in (("Delivered Qnty", delivered), ("Pack Size", pack_size), ("Count of Pack", count)):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return StockIncrement(False, None, f"{label} is missing or not numeric.")
        if not math.isfinite(float(value)) or value < 0:
            return StockIncrement(False, None, f"{label} must be finite and nonnegative.")
    if pack_size == 0:
        return StockIncrement(False, None, "Pack Size must be greater than zero.")
    if count < 0:
        return StockIncrement(False, None, "Count of Pack must be nonnegative.")

    try:
        delivered_measure = normalize_measurement(float(delivered), str(unit))
        pack_measure = normalize_measurement(float(pack_size), str(unit))
    except IncompatibleUnitsError as error:
        return StockIncrement(False, None, f"Unsupported or incompatible farmer unit: {error}")
    if delivered_measure.dimension != pack_measure.dimension:
        return StockIncrement(False, None, "Delivered quantity and pack size use incompatible units.")

    computed_count = delivered_measure.value / pack_measure.value
    if not math.isclose(computed_count, float(count), rel_tol=tolerance, abs_tol=tolerance):
        return StockIncrement(
            False,
            None,
            "Delivered Qnty does not equal Pack Size times Count of Pack.",
            delivered_measure.value,
            computed_count,
        )

    catalogue_size = catalogue_product.size
    if catalogue_size is None:
        return StockIncrement(False, None, "Catalogue variant size or unit is unknown.", delivered_measure.value, computed_count)
    if catalogue_size.dimension != pack_measure.dimension:
        return StockIncrement(False, None, "Catalogue stock unit is incompatible with the farmer pack unit.", delivered_measure.value, computed_count)
    if not (catalogue_size.low - tolerance <= pack_measure.value <= catalogue_size.high + tolerance):
        return StockIncrement(False, None, "Farmer pack size does not match the catalogue stock unit.", delivered_measure.value, computed_count)

    return StockIncrement(True, float(count), "Delivered quantity and catalogue pack unit validated.", delivered_measure.value, computed_count)
