from hashlib import sha256
from pathlib import Path

import pytest

from core.ingestion import read_table
from core.output_validation import OutputValidationError, validate_reconciliation_outputs
from core.updater import update_catalogue
from reporting.excel_reports import write_matching_report


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CATALOGUE = PROJECT_ROOT / "data" / "input" / "Product Details XL.xls"
FARMER = PROJECT_ROOT / "data" / "input" / "Farmer Extract XL.xls"


def _write_fixture(tmp_path: Path, *, omit_farmer_row: bool = False):
    catalogue = read_table(CATALOGUE, "Products", data_only=True)
    farmer = read_table(FARMER, "Product Orders", data_only=True)
    updated_path = update_catalogue(CATALOGUE, tmp_path / "updated.xlsx", [])
    unmatched = [
        {
            "Farmer Row": row_number,
            "Source Product": record["Product name"],
            "Farmer Category": record["Product Category"],
            "Best Candidate": None,
            "Similarity Score": None,
            "Evidence Coverage (%)": 0,
            "Matching Strategies": [],
            "Failure Code": "LOW_SIMILARITY",
            "Reason": "No automatic match in fixture.",
            "Suggested Action": "Review candidate manually.",
        }
        for row_number, record in zip(farmer.row_numbers, farmer.records)
    ]
    if omit_farmer_row:
        unmatched.pop()
    not_updated = [
        {
            "Catalogue Row": row_number,
            "Product": record.get("parent_product_name"),
            "Variant": record.get("child_product_name"),
            "Current Price": record.get("price"),
            "Current MRP": record.get("mrp_price"),
            "Current Stock": record.get("stock"),
            "Reason": "No approved fixture match.",
        }
        for row_number, record in zip(catalogue.row_numbers, catalogue.records)
    ]
    counts = {
        "catalogue_records": len(catalogue.records),
        "farmer_records": len(farmer.records),
        "auto_approved_count": 0,
        "manual_review_count": 0,
        "unmatched_count": len(unmatched),
        "approved_exact_matches": 0,
        "approved_fuzzy_matches": 0,
        "approved_semantic_matches": 0,
        "approved_attribute_matches": 0,
        "approved_unclassified_matches": 0,
        "manual_review_exact_candidates": 0,
        "manual_review_fuzzy_candidates": 0,
        "manual_review_semantic_candidates": 0,
        "manual_review_attribute_candidates": 0,
        "manual_review_unclassified_candidates": 0,
        "worker_task_count": 0,
        "worker_terminal_outcome_count": 0,
        "worker_success_count": 0,
        "worker_no_match_count": 0,
        "worker_unavailable_count": 0,
        "worker_skipped_count": 0,
        "worker_attempt_count": 0,
        "worker_retry_count": 0,
        "stock_review_count": 0,
        "embedding_cache_hits": 0,
        "embedding_cache_misses": 0,
        "embedding_cache_state": "not_used",
        "source_data_validation_error_count": 0,
        "catalogue_identifier_warning_count": 0,
        "candidate_attribute_incompatibility_count": 0,
        "stock_conversion_failure_count": 0,
        "matching_failure_count": 0,
    }
    report_path = write_matching_report(
        tmp_path / "report.xlsx",
        matched=[],
        ambiguous=[],
        unmatched=unmatched,
        catalogue_not_updated=not_updated,
        source_validation_errors=[],
        identifier_warnings=[],
        attribute_incompatibilities=[],
        stock_conversion_failures=[],
        matching_failures=[],
        summary=counts,
    )
    return updated_path, report_path, counts


def _validate(updated_path, report_path, summary):
    validate_reconciliation_outputs(
        catalogue_source=CATALOGUE,
        farmer_source=FARMER,
        updated_catalogue=updated_path,
        matching_report=report_path,
        catalogue_hash=sha256(CATALOGUE.read_bytes()).hexdigest(),
        farmer_hash=sha256(FARMER.read_bytes()).hexdigest(),
        summary=summary,
        approved_updates=[],
    )


def test_output_validation_accepts_complete_workbooks(tmp_path) -> None:
    updated_path, report_path, summary = _write_fixture(tmp_path)
    _validate(updated_path, report_path, summary)


def test_output_validation_rejects_omitted_farmer_row(tmp_path) -> None:
    updated_path, report_path, summary = _write_fixture(tmp_path, omit_farmer_row=True)
    with pytest.raises(OutputValidationError, match="cover every farmer row exactly once"):
        _validate(updated_path, report_path, summary)
