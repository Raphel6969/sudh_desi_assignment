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
            "auto_match_count": len(rows_by_sheet["Matched_Products"]),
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
        if any(
            str(row[4]).casefold() == "error"
            for row in rows_by_sheet["Data_Validation_Errors"]
            if len(row) > 4 and row[4] is not None
        ):
            raise OutputValidationError("Input validation errors remain in the generated report.")
    finally:
        workbook.close()


def _file_hash(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()
