"""Conservative name and measurement normalization helpers."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass


UNIT_DEFINITIONS: dict[str, tuple[str, float]] = {
    "kg": ("mass", 1000.0),
    "kilogram": ("mass", 1000.0),
    "kilograms": ("mass", 1000.0),
    "g": ("mass", 1.0),
    "gm": ("mass", 1.0),
    "gram": ("mass", 1.0),
    "grams": ("mass", 1.0),
    "ml": ("volume", 1.0),
    "millilitre": ("volume", 1.0),
    "milliliter": ("volume", 1.0),
    "l": ("volume", 1000.0),
    "ltr": ("volume", 1000.0),
    "liter": ("volume", 1000.0),
    "litre": ("volume", 1000.0),
    "piece": ("piece", 1.0),
    "pc": ("piece", 1.0),
    "pcs": ("piece", 1.0),
    "pieces": ("piece", 1.0),
    "bundle": ("bundle", 1.0),
    "bundles": ("bundle", 1.0),
    "punnet": ("punnet", 1.0),
}


class IncompatibleUnitsError(ValueError):
    """Raised when unit conversion would cross incompatible dimensions."""


def normalize_name(value: str | None, *, synonyms: dict[str, str] | None = None) -> str:
    """Normalize casing, Unicode and punctuation without removing descriptors."""

    if value is None:
        return ""
    normalized = unicodedata.normalize("NFKC", str(value)).casefold()
    chars = [
        char if char.isalnum() or unicodedata.category(char).startswith("M") else " "
        for char in normalized
    ]
    normalized = " ".join("".join(chars).split())
    if not synonyms:
        return normalized

    replacements = {
        normalize_name(source): normalize_name(target)
        for source, target in synonyms.items()
    }
    return " ".join(replacements.get(token, token) for token in normalized.split())


def token_sort_key(value: str | None) -> str:
    """Return a normalized token order key for word-order comparisons."""

    return " ".join(sorted(normalize_name(value).split()))


def normalize_unit(unit: str | None) -> tuple[str, str, float]:
    """Return canonical unit, dimension, and scale to the canonical base."""

    key = normalize_name(unit)
    if key not in UNIT_DEFINITIONS:
        raise IncompatibleUnitsError(f"Unsupported or unknown unit: {unit!r}")
    dimension, scale = UNIT_DEFINITIONS[key]
    canonical = {
        "mass": "g",
        "volume": "ml",
        "piece": "piece",
        "bundle": "bundle",
        "punnet": "punnet",
    }[dimension]
    return canonical, dimension, scale


def convert_quantity(value: float, from_unit: str, to_unit: str) -> float:
    """Convert compatible units to the requested unit, preserving fractions."""

    from_canonical, from_dimension, from_scale = normalize_unit(from_unit)
    to_canonical, to_dimension, to_scale = normalize_unit(to_unit)
    if from_dimension != to_dimension:
        raise IncompatibleUnitsError(f"Cannot convert {from_unit!r} to {to_unit!r}.")
    if from_canonical != to_canonical:
        raise IncompatibleUnitsError(f"Cannot convert {from_unit!r} to {to_unit!r}.")
    return value * from_scale / to_scale


@dataclass(frozen=True)
class NormalizedMeasurement:
    value: float
    unit: str
    dimension: str


def normalize_measurement(value: float, unit: str) -> NormalizedMeasurement:
    """Convert supported measurements to g/ml or a count unit."""

    canonical, dimension, scale = normalize_unit(unit)
    return NormalizedMeasurement(value * scale, canonical, dimension)

