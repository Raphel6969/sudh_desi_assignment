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
    source_arithmetic_valid: bool = False
    failure_code: str | None = None


def validate_pack_arithmetic(
    record: dict[str, Any],
    *,
    tolerance: float = 1e-6,
) -> StockIncrement:
    """Validate delivered quantity, pack size, and pack count independently."""

    delivered = record.get("Delivered Qnty")
    pack_size = record.get("Pack Size")
    count = record.get("Count of Pack")
    unit = record.get("Unit")
    for label, value in (("Delivered Qnty", delivered), ("Pack Size", pack_size), ("Count of Pack", count)):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return StockIncrement(False, None, f"{label} is missing or not numeric.", failure_code="SOURCE_QUANTITY_INVALID")
        if not math.isfinite(float(value)) or value < 0:
            return StockIncrement(False, None, f"{label} must be finite and nonnegative.", failure_code="SOURCE_QUANTITY_INVALID")
    if pack_size == 0:
        return StockIncrement(False, None, "Pack Size must be greater than zero.", failure_code="SOURCE_PACK_SIZE_INVALID")

    try:
        delivered_measure = normalize_measurement(float(delivered), str(unit))
        pack_measure = normalize_measurement(float(pack_size), str(unit))
    except IncompatibleUnitsError as error:
        return StockIncrement(False, None, f"Unsupported or incompatible farmer unit: {error}", failure_code="SOURCE_UNIT_UNSUPPORTED")
    if delivered_measure.dimension != pack_measure.dimension:
        return StockIncrement(False, None, "Delivered quantity and pack size use incompatible units.", failure_code="SOURCE_UNIT_MISMATCH")

    computed_count = delivered_measure.value / pack_measure.value
    if not math.isclose(computed_count, float(count), rel_tol=tolerance, abs_tol=tolerance):
        return StockIncrement(
            False,
            None,
            "Delivered Qnty does not equal Pack Size times Count of Pack.",
            delivered_measure.value,
            computed_count,
            False,
            "PACK_ARITHMETIC_MISMATCH",
        )
    return StockIncrement(
        True,
        float(count),
        "Delivered quantity equals Pack Size times Count of Pack.",
        delivered_measure.value,
        computed_count,
        True,
    )


def validate_stock_increment(
    record: dict[str, Any],
    catalogue_product: CanonicalProduct,
    *,
    tolerance: float = 1e-6,
) -> StockIncrement:
    """Validate pack arithmetic and ensure the pack matches the catalogue unit."""

    arithmetic = validate_pack_arithmetic(record, tolerance=tolerance)
    if not arithmetic.valid:
        return arithmetic
    pack_size = record["Pack Size"]
    unit = record["Unit"]
    pack_measure = normalize_measurement(float(pack_size), str(unit))
    delivered_measure_value = arithmetic.delivered_in_base_units
    computed_count = arithmetic.expected_pack_count

    catalogue_unit = catalogue_product.source_values.get("unit")
    try:
        catalogue_stock_measure = normalize_measurement(1.0, str(catalogue_unit or ""))
    except IncompatibleUnitsError as error:
        return StockIncrement(
            False, None,
            f"Catalogue stock unit is unknown or unsupported: {error}",
            delivered_measure_value, computed_count, True, "CATALOGUE_STOCK_UNIT_UNKNOWN",
        )
    if catalogue_stock_measure.dimension != pack_measure.dimension:
        return StockIncrement(
            False, None,
            "Catalogue inventory is tracked in "
            f"{catalogue_stock_measure.dimension!r} units, while the farmer pack uses "
            f"{pack_measure.dimension!r}; no conversion rule is configured.",
            delivered_measure_value, computed_count, True, "STOCK_UNIT_INCOMPATIBLE",
        )

    catalogue_size = catalogue_product.size
    if catalogue_size is None:
        return StockIncrement(False, None, "Catalogue variant size or unit is unknown.", delivered_measure_value, computed_count, True, "CATALOGUE_VARIANT_SIZE_UNKNOWN")
    if catalogue_size.dimension != pack_measure.dimension:
        return StockIncrement(False, None, "Catalogue variant size dimension is incompatible with the farmer pack unit.", delivered_measure_value, computed_count, True, "VARIANT_UNIT_INCOMPATIBLE")
    if not (catalogue_size.low - tolerance <= pack_measure.value <= catalogue_size.high + tolerance):
        return StockIncrement(False, None, "Farmer pack size does not match the catalogue variant size.", delivered_measure_value, computed_count, True, "PACK_SIZE_VARIANT_MISMATCH")

    return StockIncrement(True, float(record["Count of Pack"]), "Pack arithmetic, stock unit, and catalogue variant size validated.", delivered_measure_value, computed_count, True)
