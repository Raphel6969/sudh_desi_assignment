"""Strict validation for completed reconciliation workbooks."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from core.ingestion import read_table
from reporting.excel_reports import SHEET_COLUMNS


class OutputValidationError(RuntimeError):
    """Raised when generated workbooks are incomplete or disagree."""


def validate_reconciliation_outputs(
    *,
    catalogue_source: str | Path,
    farmer_source: str | Path,
    updated_catalogue: str | Path,
    matching_report: str | Path,
    catalogue_hash: str,
    farmer_hash: str,
    summary: dict[str, Any],
    approved_updates: list[Any],
) -> None:
    """Check row coverage, report totals, catalogue preservation, and inputs."""

    source_path = Path(catalogue_source)
    farmer_path = Path(farmer_source)
    updated_path = Path(updated_catalogue)
    report_path = Path(matching_report)
    if source_path.resolve() == updated_path.resolve():
        raise OutputValidationError("Updated catalogue must be a separate file from the input.")
    if _file_hash(source_path) != catalogue_hash or _file_hash(farmer_path) != farmer_hash:
        raise OutputValidationError("An input workbook changed during reconciliation.")

    source = read_table(source_path, "Products", data_only=True)
    farmer = read_table(farmer_path, "Product Orders", data_only=True)
    updated = read_table(updated_path, "Products", data_only=True)
    if updated.columns != source.columns or updated.row_numbers != source.row_numbers:
        raise OutputValidationError("Updated catalogue structure or row count differs from the input.")

    updates_by_row = {update.row_number: update.values for update in approved_updates}
    if len(updates_by_row) != len(approved_updates):
        raise OutputValidationError("Multiple approved updates target the same catalogue row.")
    for row_number, original, result in zip(source.row_numbers, source.records, updated.records):
        expected_changes = updates_by_row.get(row_number, {})
        for column in source.columns:
            expected = expected_changes.get(column, original.get(column))
            if result.get(column) != expected:
                raise OutputValidationError(
                    f"Updated catalogue row {row_number}, column {column!r} "
                    "does not match its approved value or source value."
                )

    workbook = load_workbook(report_path, read_only=True, data_only=True)
    try:
        if set(workbook.sheetnames) != set(SHEET_COLUMNS):
            raise OutputValidationError("Matching report is missing a required sheet or has unexpected sheets.")
        rows_by_sheet: dict[str, list[tuple[Any, ...]]] = {}
        for sheet_name, expected_columns in SHEET_COLUMNS.items():
            worksheet = workbook[sheet_name]
            rows = list(worksheet.iter_rows(values_only=True))
            if not rows or tuple(rows[0]) != expected_columns:
                raise OutputValidationError(f"Matching report sheet {sheet_name!r} has invalid headers.")
            rows_by_sheet[sheet_name] = [
                tuple(row) for row in rows[1:] if any(value is not None for value in row)
            ]

        farmer_rows = set(farmer.row_numbers)
        decision_sheets = (
            "Matched_Products", "Ambiguous_Matches", "Unmatched_Farmer"
        )
        decisions: list[int] = []
        for sheet_name in decision_sheets:
            decisions.extend(int(row[0]) for row in rows_by_sheet[sheet_name])
        if len(decisions) != len(set(decisions)) or set(decisions) != farmer_rows:
            raise OutputValidationError(
                "Matched, review, and unmatched sheets must cover every farmer row exactly once."
            )

        matched_rows = {int(row[3]) for row in rows_by_sheet["Matched_Products"]}
        updated_rows = set(updates_by_row)
        if matched_rows != updated_rows:
            raise OutputValidationError("Approved updates and matched report rows do not tally.")
        not_updated_rows = {int(row[0]) for row in rows_by_sheet["Catalogue_Not_Updated"]}
        if not_updated_rows != set(source.row_numbers) - updated_rows:
            raise OutputValidationError("Catalogue not-updated rows do not cover the remaining catalogue.")

        expected_counts = {
            "catalogue_records": len(source.records),
            "farmer_records": len(farmer.records),
            "auto_approved_count": len(rows_by_sheet["Matched_Products"]),
            "manual_review_count": len(rows_by_sheet["Ambiguous_Matches"]),
            "unmatched_count": len(rows_by_sheet["Unmatched_Farmer"]),
        }
        for metric, expected in expected_counts.items():
            if summary.get(metric) != expected:
                raise OutputValidationError(f"Run summary metric {metric!r} does not match the workbook rows.")

        report_summary = {
            str(row[0]): row[1] for row in rows_by_sheet["Execution_Summary"]
        }
        for metric, expected in expected_counts.items():
            if report_summary.get(metric) != expected:
                raise OutputValidationError(f"Execution Summary sheet has an incorrect {metric!r} value.")

        for sheet_name, coverage_index, strategies_index in (
            ("Matched_Products", 7, 8),
            ("Ambiguous_Matches", 7, 8),
            ("Unmatched_Farmer", 5, 6),
        ):
            for row in rows_by_sheet[sheet_name]:
                coverage = row[coverage_index]
                if not isinstance(coverage, (int, float)) or not 0 <= coverage <= 100:
                    raise OutputValidationError(f"{sheet_name} contains invalid evidence coverage.")
                if not isinstance(row[strategies_index], str):
                    raise OutputValidationError(f"{sheet_name} is missing matching strategy attribution.")

        method_counts = [
            int(report_summary.get(metric, 0) or 0)
            for metric in (
                "final_exact_match_count",
                "final_fuzzy_match_count",
                "final_semantic_match_count",
            )
        ]
        scored_decisions = (
            len(rows_by_sheet["Matched_Products"])
            + len(rows_by_sheet["Ambiguous_Matches"])
            + sum(1 for row in rows_by_sheet["Unmatched_Farmer"] if row[3] is not None)
        )
        if sum(method_counts) != scored_decisions:
            raise OutputValidationError("Final method counts do not cover selected candidate decisions.")

        worker_outcomes = int(report_summary.get("worker_outcome_count", 0) or 0)
        worker_states = sum(
            int(report_summary.get(f"worker_{state}_count", 0) or 0)
            for state in ("success", "no_match", "unavailable", "skipped")
        )
        if worker_states != worker_outcomes:
            raise OutputValidationError("Worker state counts do not tally with worker outcomes.")
        attempts = int(report_summary.get("worker_attempt_count", 0) or 0)
        retries = int(report_summary.get("worker_retry_count", 0) or 0)
        skipped = int(report_summary.get("worker_skipped_count", 0) or 0)
        if attempts != worker_outcomes - skipped + retries:
            raise OutputValidationError("Worker attempts, retries, and skipped counts do not reconcile.")

        category_counts = {
            "source_data_validation_error_count": "Source_Data_Validation_Errors",
            "catalogue_identifier_warning_count": "Catalogue_Identifier_Warnings",
            "candidate_attribute_incompatibility_count": "Candidate_Attr_Incompat",
            "stock_conversion_failure_count": "Stock_Conversion_Failures",
            "matching_failure_count": "Matching_Failures",
        }
        for metric, sheet_name in category_counts.items():
            if int(report_summary.get(metric, -1)) != len(rows_by_sheet[sheet_name]):
                raise OutputValidationError(f"Execution Summary count {metric!r} does not match its detail sheet.")
    finally:
        workbook.close()


def _file_hash(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()
