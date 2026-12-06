from core.attributes import catalogue_product, farmer_product
from core.candidate_generation import CandidateIndex, generate_candidates
from matching.attribute_matcher import match_attributes
from matching.exact import match_exact
from matching.fuzzy import score_names


def catalogue_row(
    name: str,
    child: str,
    *,
    product_id: str,
    item_code: str,
    category: str = "Veggies & Fruits",
    subcategory: str = "Vegetables",
    quantity: int = 250,
    unit: str = "gm",
) -> dict:
    return {
        "product_id": product_id,
        "parent_product_name": name,
        "child_product_name": child,
        "item_code": item_code,
        "quantity": quantity,
        "unit": unit,
        "Category": category,
        "Sub-category": subcategory,
    }


def test_exact_matching_does_not_trust_duplicate_item_codes() -> None:
    rows = [
        catalogue_product(catalogue_row("Yellow Capsicum", "250 gm", product_id="1", item_code="DUP"), source_id="cat:1"),
        catalogue_product(catalogue_row("Red Capsicum", "250 gm", product_id="2", item_code="DUP"), source_id="cat:2"),
    ]
    incoming = farmer_product({"Product name": "Yellow Capsicum", "Product Category": "Vegetables"})

    result = match_exact(incoming, rows, incoming_item_code="DUP")

    assert result.candidate_id is None
    assert result.evidence["kind"] == "duplicate_item_code"


def test_exact_matching_reports_parent_with_multiple_variants_as_collision() -> None:
    rows = [
        catalogue_product(catalogue_row("Yellow Capsicum", "250 gm", product_id="1", item_code="A"), source_id="cat:1"),
        catalogue_product(catalogue_row("Yellow Capsicum", "500 gm", product_id="2", item_code="B", quantity=500), source_id="cat:2"),
    ]
    incoming = farmer_product({"Product name": "Yellow Capsicum", "Product Category": "Vegetables"})

    result = match_exact(incoming, rows)

    assert result.candidate_id is None
    assert result.evidence["kind"] == "identity_collision"


def test_candidate_generation_keeps_broad_category_and_size_evidence() -> None:
    row = catalogue_row(
        "Yellow Capsicum",
        "450-550 gm",
        product_id="10",
        item_code="YELLOW",
        subcategory="Salads",
        quantity=500,
    )
    product = catalogue_product(row, source_id="cat:10")
    incoming = farmer_product(
        {"Product name": "Yellow Capsicum", "Product Category": "Vegetables", "Unit": "kg", "Pack Size": 0.5}
    )

    candidates = generate_candidates(incoming, [product])

    assert len(candidates) == 1
    assert "category_unknown" in candidates[0].reasons
    assert "size_compatible" in candidates[0].reasons
    evidence = match_attributes(incoming, candidates[0]).evidence
    assert evidence["category_status"] == "unknown"
    assert "does not verify catalogue subcategory 'Salads'" in evidence["category_reason"]


def test_candidate_index_retrieves_category_bucket_without_scanning_catalogue() -> None:
    rows = [
        catalogue_product(
            catalogue_row(
                f"Grain Item {index}", "1 kg", product_id=str(index),
                item_code=f"G{index}", category="Groceries", subcategory="Grains-Pulses",
                quantity=1, unit="kg",
            ),
            source_id=f"cat:{index}",
        )
        for index in range(100)
    ]
    target = catalogue_product(
        catalogue_row("Yellow Capsicum", "250 gm", product_id="target", item_code="Y", subcategory="Salads"),
        source_id="cat:target",
    )
    index = CandidateIndex([*rows, target])
    incoming = farmer_product({"Product name": "Yellow Capsicum", "Product Category": "Vegetables"})

    retrieved = index.retrieve(incoming)

    assert len(index.products) == 101
    assert [product.source_id for product in retrieved] == ["cat:target"]


def test_attribute_matcher_rejects_incompatible_dimensions() -> None:
    row = catalogue_row(
        "Papaya",
        "950-1050 gm",
        product_id="11",
        item_code="PAPAYA",
        subcategory="Fruits",
        quantity=1,
        unit="Piece",
    )
    product = catalogue_product(row, source_id="cat:11")
    incoming = farmer_product(
        {"Product name": "Papaya", "Product Category": "Fruits", "Unit": "Bundle", "Pack Size": 1}
    )
    candidate = generate_candidates(incoming, [product])[0]

    result = match_attributes(incoming, candidate)

    assert result.evidence["compatible"] is False
    assert "incompatible_unit_dimensions" in result.evidence["hard_conflicts"]


def test_fuzzy_signals_handle_word_order_and_spelling_noise() -> None:
    scores = score_names("Green Capsicum Fresh", "Fresh Green Capsicumm")

    assert scores["token_sort_ratio"] > 80
    assert scores["token_set_ratio"] > 80
