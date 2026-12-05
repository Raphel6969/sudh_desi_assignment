"""Small, explicit schema and value checks for source rows."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Iterable


@dataclass(frozen=True)
class ValidationIssue:
    row_number: int
    field: str
    code: str
    message: str
    severity: str = "error"


def validate_schema(columns: Iterable[str], required: Iterable[str]) -> list[ValidationIssue]:
    """Report required columns that are absent from a source table."""

    actual = set(columns)
    return [
        ValidationIssue(0, field, "missing_column", f"Required column {field!r} is missing.")
        for field in required
        if field not in actual
    ]


def validate_numeric_fields(
    records: Iterable[dict[str, Any]],
    fields: Iterable[str],
    *,
    allow_missing: bool = False,
) -> list[ValidationIssue]:
    """Reject nonnumeric and negative values without coercing source data."""

    issues: list[ValidationIssue] = []
    for row_number, record in enumerate(records, start=2):
        for field in fields:
            value = record.get(field)
            if value is None or (isinstance(value, str) and not value.strip()):
                if not allow_missing:
                    issues.append(
                        ValidationIssue(row_number, field, "missing_value", "A numeric value is required.")
                    )
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                issues.append(
                    ValidationIssue(row_number, field, "not_numeric", f"Expected a number, found {value!r}.")
                )
            elif not math.isfinite(float(value)):
                issues.append(
                    ValidationIssue(row_number, field, "non_finite_value", f"Non-finite value {value!r} is invalid.")
                )
            elif value < 0:
                issues.append(
                    ValidationIssue(row_number, field, "negative_value", f"Negative value {value!r} is invalid.")
                )
    return issues
