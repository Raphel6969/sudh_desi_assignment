"""Product size extraction and canonical identity representation."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
from typing import Any

from core.normalization import normalize_measurement, normalize_name


SIZE_PATTERN = re.compile(
    r"(?P<low>\d+(?:\.\d+)?)\s*(?:-|–|—|to)\s*"
    r"(?P<high>\d+(?:\.\d+)?)\s*(?P<unit>kg|kilograms?|gm|g|grams?|ml|ltr|lit(?:er|re)s?)\b",
    re.IGNORECASE,
)
SINGLE_SIZE_PATTERN = re.compile(
    r"(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>kg|kilograms?|gm|g|grams?|ml|ltr|lit(?:er|re)s?)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SizeRange:
    low: float
    high: float
    unit: str
    dimension: str

    def overlaps(self, other: "SizeRange") -> bool:
        return (
            self.dimension == other.dimension
            and self.unit == other.unit
            and self.low <= other.high
            and other.low <= self.high
        )


def extract_size(
    text: str | None,
    *,
    quantity: float | None = None,
    unit: str | None = None,
) -> SizeRange | None:
    """Extract a numeric size/range; missing or nonnumeric variants stay unknown."""

    if quantity is not None and unit:
        measurement = normalize_measurement(float(quantity), unit)
        return SizeRange(measurement.value, measurement.value, measurement.unit, measurement.dimension)

    source = str(text or "")
    range_match = SIZE_PATTERN.search(source)
    if range_match:
        low = float(range_match.group("low"))
        high = float(range_match.group("high"))
        if low > high:
            low, high = high, low
        low_measurement = normalize_measurement(low, range_match.group("unit"))
        high_measurement = normalize_measurement(high, range_match.group("unit"))
        return SizeRange(
            low_measurement.value,
            high_measurement.value,
            low_measurement.unit,
            low_measurement.dimension,
        )

    single_match = SINGLE_SIZE_PATTERN.search(source)
    if single_match:
        measurement = normalize_measurement(
            float(single_match.group("value")), single_match.group("unit")
        )
        return SizeRange(
            measurement.value,
            measurement.value,
            measurement.unit,
            measurement.dimension,
        )
    return None


@dataclass(frozen=True)
class CanonicalProduct:
    source_id: str
    source_values: dict[str, Any]
    base_name: str
    parent_name: str
    child_variant: str
    category: str | None
    subcategory: str | None
    brand: str | None
    size: SizeRange | None
    product_type: str | None
    item_code: str | None

    @property
    def identity_fingerprint(self) -> str:
        size_payload = None
        if self.size:
            size_payload = [self.size.low, self.size.high, self.size.unit, self.size.dimension]
        payload = {
            "base_name": normalize_name(self.base_name),
            "parent_name": normalize_name(self.parent_name),
            "child_variant": normalize_name(self.child_variant),
            "category": normalize_name(self.category),
            "subcategory": normalize_name(self.subcategory),
            "brand": normalize_name(self.brand),
            "size": size_payload,
            "product_type": normalize_name(self.product_type),
        }
        serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def catalogue_product(record: dict[str, Any], *, source_id: str | None = None) -> CanonicalProduct:
    """Build canonical attributes from one catalogue row, preserving originals."""

    parent = str(record.get("parent_product_name") or "").strip()
    child = str(record.get("child_product_name") or "").strip()
    size = extract_size(child)
    if size is None:
        quantity = record.get("quantity")
        unit = record.get("unit")
        if isinstance(quantity, (int, float)) and unit:
            try:
                size = extract_size("", quantity=float(quantity), unit=str(unit))
            except ValueError:
                size = None
    if source_id is None:
        serialized = json.dumps(record, ensure_ascii=False, sort_keys=True, default=str)
        source_id = "catalogue:" + hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:16]
    return CanonicalProduct(
        source_id=source_id,
        source_values=dict(record),
        base_name=parent,
        parent_name=parent,
        child_variant=child,
        category=str(record.get("Category") or "") or None,
        subcategory=str(record.get("Sub-category") or "") or None,
        brand=str(record.get("Brand") or "") or None,
        size=size,
        product_type=str(record.get("type") or "") or None,
        item_code=str(record.get("item_code") or "") or None,
    )


def farmer_product(record: dict[str, Any], *, source_id: str | None = None) -> CanonicalProduct:
    """Build canonical attributes from one farmer row, preserving originals."""

    name = str(record.get("Product name") or "").strip()
    unit = str(record.get("Unit") or "")
    pack_size = record.get("Pack Size")
    size = None
    if isinstance(pack_size, (int, float)) and unit:
        try:
            size = extract_size("", quantity=float(pack_size), unit=unit)
        except ValueError:
            size = None
    if size is None:
        size = extract_size(name)
    return CanonicalProduct(
        source_id=source_id or name,
        source_values=dict(record),
        base_name=name,
        parent_name=name,
        child_variant="",
        category=str(record.get("Product Category") or "") or None,
        subcategory=None,
        brand=None,
        size=size,
        product_type=None,
        item_code=None,
    )
