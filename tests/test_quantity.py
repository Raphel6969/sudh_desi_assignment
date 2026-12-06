from core.attributes import catalogue_product, farmer_product
from core.quantity import validate_pack_arithmetic, validate_stock_increment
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


def test_papaya_piece_stock_is_not_equivalent_to_kilogram_pack() -> None:
    papaya = catalogue_product(
        {
            "parent_product_name": "Papaya",
            "child_product_name": "950-1050 gm",
            "quantity": 1,
            "unit": "Piece",
        }
    )
    farmer_record = {
        "Delivered Qnty": 5,
        "Pack Size": 1,
        "Count of Pack": 5,
        "Unit": "kg",
    }

    result = validate_stock_increment(farmer_record, papaya)

    assert validate_pack_arithmetic(farmer_record).valid is True
    assert result.valid is False
    assert result.source_arithmetic_valid is True
    assert result.failure_code == "STOCK_UNIT_INCOMPATIBLE"


def test_rose_apple_valid_pack_math_does_not_create_missing_250g_variant() -> None:
    rose_apple_500g = catalogue_product(
        {
            "parent_product_name": "Rose Apple/Panneer - Natural",
            "child_product_name": "500 gm",
            "quantity": 500,
            "unit": "gm",
        }
    )
    farmer_record = {
        "Delivered Qnty": 2,
        "Pack Size": 0.25,
        "Count of Pack": 8,
        "Unit": "kg",
    }

    arithmetic = validate_pack_arithmetic(farmer_record)
    stock_result = validate_stock_increment(farmer_record, rose_apple_500g)

    assert arithmetic.valid is True
    assert arithmetic.expected_pack_count == 8
    assert stock_result.valid is False
    assert stock_result.failure_code == "PACK_SIZE_VARIANT_MISMATCH"


def test_cosine_score_mapping_does_not_treat_zero_similarity_as_half_match() -> None:
    assert normalize_cosine_score(0.82) == 82
    assert normalize_cosine_score(0) == 0
    assert normalize_cosine_score(-0.1) == 0
