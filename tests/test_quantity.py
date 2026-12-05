from core.attributes import catalogue_product, farmer_product
from core.quantity import validate_stock_increment
from matching.semantic import normalize_cosine_score


def test_pack_count_validates_and_returns_pack_increment() -> None:
    catalogue = catalogue_product(
        {
            "product_id": "1",
            "parent_product_name": "Yellow Capsicum",
            "child_product_name": "200-300 gm",
            "quantity": 500,
            "unit": "gm",
            "Category": "Veggies & Fruits",
            "Sub-category": "Salads",
        },
        source_id="catalogue:2",
    )
    incoming = farmer_product({"Product name": "Yellow Capsicum", "Unit": "kg", "Pack Size": 0.25})
    result = validate_stock_increment(
        {"Delivered Qnty": 2, "Pack Size": 0.25, "Count of Pack": 8, "Unit": "kg"},
        catalogue,
    )
    assert result.valid is True
    assert result.increment == 8
    assert incoming.size is not None


def test_pack_arithmetic_or_catalogue_unit_mismatch_requires_review() -> None:
    catalogue = catalogue_product(
        {
            "product_id": "1",
            "parent_product_name": "Yellow Capsicum",
            "child_product_name": "250 gm",
            "quantity": 250,
            "unit": "gm",
        },
        source_id="catalogue:2",
    )
    arithmetic = validate_stock_increment(
        {"Delivered Qnty": 2, "Pack Size": 0.5, "Count of Pack": 5, "Unit": "kg"},
        catalogue,
    )
    mismatch = validate_stock_increment(
        {"Delivered Qnty": 2, "Pack Size": 0.5, "Count of Pack": 4, "Unit": "kg"},
        catalogue,
    )
    assert arithmetic.valid is False
    assert mismatch.valid is False


def test_cosine_score_mapping_does_not_treat_zero_similarity_as_half_match() -> None:
    assert normalize_cosine_score(0.82) == 82
    assert normalize_cosine_score(0) == 0
    assert normalize_cosine_score(-0.1) == 0
