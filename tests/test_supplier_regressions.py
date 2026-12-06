from pathlib import Path
import re
from hashlib import sha256

import pytest
from openpyxl import load_workbook
from openpyxl import Workbook

from core.attributes import catalogue_product, farmer_product
from core.candidate_generation import Candidate, CandidateIndex, generate_candidates
from core.config import load_config
from core.ingestion import read_table
from core.quantity import validate_stock_increment
from core.reconcile import (
    _catalogue_identifier_warnings,
    _embedding_cache_state,
    _validated_prices,
    _variant_not_found,
    reconcile,
)
from infrastructure.cache import DuplicateImportError
from core.taxonomy import Compatibility, resolve_category
from core.validation import validate_numeric_fields
from matching.attribute_matcher import match_attributes
from matching.exact import match_exact


ROOT = Path(__file__).resolve().parents[1]
CATALOGUE_PATH = ROOT / "data" / "input" / "Product Details XL.xls"
FARMER_PATH = ROOT / "data" / "input" / "Farmer Extract XL.xls"
CATALOGUE_ROW_BY_FORMERLY_APPROVED_NAME = {
    "Palak": 89,
    "Yellow Capsicum": 517,
    "Raw Banana": 527,
    "Papaya": 522,
}
PREVIOUSLY_UNMATCHED_NAMES = (
    "Cauliflower, 1 pc",
    "Lettuce Green",
    "Mint Leaves",
    "Beetroot Ooty",
    "Rose Apple",
)


@pytest.fixture(scope="module")
def supplied_tables():
    catalogue = read_table(CATALOGUE_PATH, "Products", data_only=True)
    farmer = read_table(FARMER_PATH, "Product Orders", data_only=True)
    products = [
        catalogue_product(row, source_id=f"catalogue:{row_number}")
        for row, row_number in zip(catalogue.records, catalogue.row_numbers)
    ]
    return catalogue, farmer, products


@pytest.mark.parametrize(
    ("name", "expected_category", "expected_stock_valid"),
    [
        ("Palak", Compatibility.COMPATIBLE, True),
        ("Yellow Capsicum", Compatibility.UNKNOWN, True),
        ("Raw Banana", Compatibility.UNKNOWN, True),
        ("Papaya", Compatibility.COMPATIBLE, False),
    ],
)
def test_previously_auto_approved_records_pass_only_verified_gates(
    supplied_tables, name, expected_category, expected_stock_valid
) -> None:
    catalogue, farmer, products = supplied_tables
    farmer_record = next(row for row in farmer.records if row["Product name"] == name)
    farmer_row = farmer.row_numbers[farmer.records.index(farmer_record)]
    catalogue_row = CATALOGUE_ROW_BY_FORMERLY_APPROVED_NAME[name]
    product = next(item for item in products if item.source_id == f"catalogue:{catalogue_row}")
    incoming = farmer_product(farmer_record, source_id=f"farmer:{farmer_row}")
    config = load_config(ROOT / "config.yaml")
    category = resolve_category(
        farmer_record["Product Category"], product.category, product.subcategory,
        aliases=config["category_aliases"],
    )
    candidate = Candidate(product, (), 0)
    attributes = match_attributes(incoming, candidate, category_aliases=config["category_aliases"])
    stock = validate_stock_increment(farmer_record, product)

    assert category.status is expected_category
    assert stock.valid is expected_stock_valid
    if name == "Yellow Capsicum":
        assert "Salads" in category.reason
    if name == "Papaya":
        assert stock.failure_code == "STOCK_UNIT_INCOMPATIBLE"
    assert attributes.evidence["category_status"] == expected_category.value


@pytest.mark.parametrize("name", PREVIOUSLY_UNMATCHED_NAMES)
def test_previously_unmatched_products_have_no_unique_exact_match(supplied_tables, name) -> None:
    _, farmer, products = supplied_tables
    farmer_record = next(row for row in farmer.records if row["Product name"] == name)
    incoming = farmer_product(farmer_record)

    exact = match_exact(incoming, products)

    assert exact.candidate_id is None
    if name == "Rose Apple":
        config = load_config(ROOT / "config.yaml")
        candidates = generate_candidates(
            incoming, CandidateIndex(products), category_aliases=config["category_aliases"]
        )
        variants = _variant_not_found(
            incoming, [{"candidate": candidate} for candidate in candidates]
        )
        assert variants is not None
        assert set(variants) == {"500 g", "1 kg"}


def test_duplicate_catalogue_identifiers_are_warnings_not_source_errors() -> None:
    warnings = _catalogue_identifier_warnings(
        [
            {"product_id": "duplicate", "item_code": "A"},
            {"product_id": "duplicate", "item_code": "A"},
            {"product_id": "unique", "item_code": "B"},
        ],
        [2, 3, 4],
    )

    assert {(row["Field"], row["Identifier"], row["Occurrences"]) for row in warnings} == {
        ("product_id", "duplicate", 2),
        ("item_code", "A", 2),
    }


def test_missing_prices_are_source_validation_errors() -> None:
    issues = validate_numeric_fields(
        [{"Sale Price": None, "MRP": 50}], ("Sale Price", "MRP")
    )

    assert [(issue.field, issue.code) for issue in issues] == [
        ("Sale Price", "missing_value")
    ]
    assert _validated_prices({"Sale Price": None, "MRP": 50}) == (None, 50)


@pytest.mark.parametrize(
    ("hits", "misses", "state"),
    [(73, 0, "warm"), (3, 2, "partial"), (0, 5, "cold"), (0, 0, "not_used")],
)
def test_embedding_cache_state_is_derived_from_run_hits_and_misses(hits, misses, state) -> None:
    assert _embedding_cache_state(hits, misses) == state


class _DeterministicTestEncoder:
    def encode(self, texts, **kwargs):
        tokens_by_text = [re.findall(r"[\w]+", text.casefold()) for text in texts]
        vectors = []
        for tokens in tokens_by_text:
            vector = [0.0] * 256
            for token in tokens:
                position = int.from_bytes(sha256(token.encode("utf-8")).digest()[:4], "big") % 256
                vector[position] += 1.0
            vectors.append(vector)
        return vectors


class _DeterministicTestModelManager:
    model_path = Path("deterministic-test-model")
    model = _DeterministicTestEncoder()


def test_supplied_run_regression_tallies_all_four_old_matches_and_five_old_unmatched(
    tmp_path, monkeypatch
) -> None:
    import core.reconcile as reconcile_module

    monkeypatch.setattr(
        reconcile_module.LocalModelManager,
        "discover",
        lambda *args, **kwargs: _DeterministicTestModelManager(),
    )
    result = reconcile(
        CATALOGUE_PATH,
        FARMER_PATH,
        project_root=tmp_path,
        output_dir=tmp_path / "output",
        config_path=ROOT / "config.yaml",
        override_import=True,
    )

    workbook = load_workbook(result["matching_report"], read_only=True, data_only=True)
    try:
        matched = {
            row[1]: row
            for row in workbook["Matched_Products"].iter_rows(min_row=2, values_only=True)
        }
        review = {
            row[1]: row
            for row in workbook["Ambiguous_Matches"].iter_rows(min_row=2, values_only=True)
        }
        unmatched = {
            row[1]: row
            for row in workbook["Unmatched_Farmer"].iter_rows(min_row=2, values_only=True)
        }
        failures = {
            row[1]: row
            for row in workbook["Matching_Failures"].iter_rows(min_row=2, values_only=True)
        }
        stock_failures = list(
            workbook["Stock_Conversion_Failures"].iter_rows(min_row=2, values_only=True)
        )
    finally:
        workbook.close()

    assert set(matched) == {"Palak"}
    assert set(review) == {"Yellow Capsicum", "Raw Banana", "Papaya"}
    assert set(unmatched) == set(PREVIOUSLY_UNMATCHED_NAMES)
    assert unmatched["Rose Apple"][8] == "VARIANT_NOT_FOUND"
    assert "250 g" in unmatched["Rose Apple"][9]
    assert any(
        row[1] == "Beetroot Ooty"
        and row[3] == "Bottle Gourd/Lauki/ (Long)"
        and row[4] == "STOCK_UNIT_INCOMPATIBLE"
        for row in stock_failures
    )
    assert result["auto_approved_count"] == 1
    assert result["manual_review_count"] == 3
    assert result["unmatched_count"] == 5
    assert failures["Rose Apple"][2] == "VARIANT_NOT_FOUND"
    assert result["stock_review_count"] == result["stock_conversion_failure_count"] == len(stock_failures) == 3
    assert result["approved_fuzzy_matches"] == 1
    assert result["approved_exact_matches"] == result["approved_semantic_matches"] == 0
    assert result["manual_review_fuzzy_candidates"] == 2
    assert result["manual_review_exact_candidates"] == 1
    assert result["manual_review_semantic_candidates"] == 0
    assert sum(
        result[f"approved_{method}_matches"]
        for method in ("exact", "fuzzy", "semantic", "attribute", "unclassified")
    ) == result["auto_approved_count"]
    assert sum(
        result[f"manual_review_{method}_candidates"]
        for method in ("exact", "fuzzy", "semantic", "attribute", "unclassified")
    ) == result["manual_review_count"]
    assert result["worker_task_count"] == result["worker_terminal_outcome_count"] == 36
    assert result["worker_attempt_count"] == 32
    assert result["worker_attempt_count"] == (
        result["worker_task_count"] - result["worker_skipped_count"] + result["worker_retry_count"]
    )
    assert result["embedding_cache_state"] in {"cold", "partial"}
    assert result["embedding_cache_misses"] > 0

    output_before = Path(result["updated_catalogue"]).read_bytes()
    with pytest.raises(DuplicateImportError):
        reconcile(
            CATALOGUE_PATH,
            FARMER_PATH,
            project_root=tmp_path,
            output_dir=tmp_path / "output",
            config_path=ROOT / "config.yaml",
            override_import=False,
        )
    assert Path(result["updated_catalogue"]).read_bytes() == output_before


def test_missing_sale_price_is_reported_and_blocks_approval(tmp_path, monkeypatch) -> None:
    import core.reconcile as reconcile_module

    monkeypatch.setattr(
        reconcile_module.LocalModelManager,
        "discover",
        lambda *args, **kwargs: _DeterministicTestModelManager(),
    )
    farmer = read_table(FARMER_PATH, "Product Orders", data_only=True)
    headers = list(farmer.columns)
    records = [dict(record) for record in farmer.records]
    records[1]["Sale Price"] = None
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Product Orders"
    worksheet.append(headers)
    for record in records:
        worksheet.append([record.get(header) for header in headers])
    farmer_copy = tmp_path / "farmer_missing_price.xlsx"
    workbook.save(farmer_copy)
    workbook.close()

    result = reconcile(
        CATALOGUE_PATH,
        farmer_copy,
        project_root=tmp_path,
        output_dir=tmp_path / "output",
        config_path=ROOT / "config.yaml",
        override_import=True,
    )
    report = load_workbook(result["matching_report"], read_only=True, data_only=True)
    try:
        source_errors = list(
            report["Source_Data_Validation_Errors"].iter_rows(min_row=2, values_only=True)
        )
        matching_failures = list(
            report["Matching_Failures"].iter_rows(min_row=2, values_only=True)
        )
        matched_names = {
            row[1] for row in report["Matched_Products"].iter_rows(min_row=2, values_only=True)
        }
    finally:
        report.close()

    assert any(row[1] == 3 and row[2] == "Sale Price" and row[3] == "missing_value" for row in source_errors)
    assert any(row[1] == "Palak" and row[2] == "SOURCE_DATA_INVALID" for row in matching_failures)
    assert "Palak" not in matched_names
