from core.attributes import extract_size
from core.normalization import (
    IncompatibleUnitsError,
    convert_quantity,
    normalize_name,
    token_sort_key,
)
from core.taxonomy import Compatibility, resolve_category
from core.validation import validate_numeric_fields, validate_schema


def test_name_normalization_preserves_meaningful_descriptors_and_unicode() -> None:
    assert normalize_name("  Organic, GREEN Capsicum! ") == "organic green capsicum"
    assert normalize_name("आधा किलो") == "आधा किलो"
    assert token_sort_key("Fresh Green Capsicum") == token_sort_key("Capsicum Fresh Green")


def test_configured_spelling_alias_is_applied() -> None:
    assert normalize_name("Capsicumm", synonyms={"capsicumm": "capsicum"}) == "capsicum"


def test_unit_conversion_preserves_fractional_values() -> None:
    assert convert_quantity(0.25, "kg", "gm") == 250
    assert convert_quantity(1.5, "ltr", "ml") == 1500
    assert convert_quantity(0.5, "Bundle", "bundles") == 0.5


def test_incompatible_units_are_rejected() -> None:
    try:
        convert_quantity(1, "kg", "ml")
    except IncompatibleUnitsError:
        pass
    else:
        raise AssertionError("Mass-to-volume conversion must require density information.")


def test_size_range_and_exact_size_are_compatible_when_overlapping() -> None:
    catalogue = extract_size("450–550 gm")
    farmer_pack = extract_size("", quantity=0.5, unit="kg")
    assert catalogue is not None and farmer_pack is not None
    assert catalogue.overlaps(farmer_pack)


def test_missing_or_non_numeric_size_stays_unknown() -> None:
    assert extract_size(None) is None
    assert extract_size("Little") is None


def test_broad_category_does_not_verify_subcategory() -> None:
    result = resolve_category("Vegetables", "Veggies & Fruits", "Salads")
    assert result.status is Compatibility.UNKNOWN
    assert "does not verify catalogue subcategory" in result.reason


def test_unknown_and_conflicting_categories_are_distinguished() -> None:
    assert resolve_category("Unmapped", "Veggies & Fruits").status is Compatibility.UNKNOWN
    assert resolve_category("Fruits", "Groceries", "Fruits").status is Compatibility.CONFLICT
    missing_subcategory = resolve_category("Leafy Vegetables", "Veggies & Fruits", None)
    assert missing_subcategory.status is Compatibility.UNKNOWN
    assert "catalogue subcategory is missing" in missing_subcategory.reason


def test_validation_reports_missing_columns_and_invalid_numbers() -> None:
    schema_issues = validate_schema(["price"], ["price", "stock"])
    value_issues = validate_numeric_fields(
        [{"price": "bad", "stock": -1}, {"price": None, "stock": 2}],
        ["price", "stock"],
    )
    assert [issue.code for issue in schema_issues] == ["missing_column"]
    assert {issue.code for issue in value_issues} == {"not_numeric", "negative_value", "missing_value"}
