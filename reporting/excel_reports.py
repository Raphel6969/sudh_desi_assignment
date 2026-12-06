"""Create a compact, auditable workbook for matches and review decisions."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter


SHEET_COLUMNS: dict[str, tuple[str, ...]] = {
    "Matched_Products": (
        "Farmer Row", "Source Product", "Farmer Category", "Catalogue Row",
        "Matched Product", "Variant", "Similarity Score", "Evidence Coverage (%)",
        "Matching Strategies", "Final Matching Method", "Candidate Margin", "Evidence",
        "Old Price", "New Price", "Old MRP", "New MRP",
        "Old Stock", "Stock Increment", "New Stock", "Decision Status",
    ),
    "Ambiguous_Matches": (
        "Farmer Row", "Source Product", "Farmer Category", "Candidate Catalogue Row",
        "Candidate Product", "Variant", "Similarity Score", "Evidence Coverage (%)",
        "Matching Strategies", "Final Matching Method", "Candidate Margin", "Attribute Compatibility",
        "Worker Availability", "Review Reasons", "Suggested Action",
    ),
    "Unmatched_Farmer": (
        "Farmer Row", "Source Product", "Farmer Category", "Best Candidate",
        "Similarity Score", "Evidence Coverage (%)", "Matching Strategies",
        "Final Matching Method", "Failure Code", "Reason", "Suggested Action",
    ),
    "Catalogue_Not_Updated": (
        "Catalogue Row", "Product", "Variant", "Current Price", "Current MRP",
        "Current Stock", "Reason",
    ),
    "Source_Data_Validation_Errors": ("Source", "Row", "Field", "Code", "Severity", "Message"),
    "Catalogue_Identifier_Warnings": ("Catalogue Rows", "Field", "Identifier", "Occurrences", "Message"),
    "Candidate_Attr_Incompat": (
        "Farmer Row", "Source Product", "Candidate Catalogue Row", "Candidate Product",
        "Variant", "Attribute", "Code", "Status", "Reason",
    ),
    "Stock_Conversion_Failures": (
        "Farmer Row", "Source Product", "Candidate Catalogue Row", "Candidate Product",
        "Failure Code", "Delivered Quantity", "Farmer Unit", "Pack Size", "Count of Pack",
        "Source Arithmetic Valid", "Reason",
    ),
    "Matching_Failures": (
        "Farmer Row", "Source Product", "Failure Code", "Best Candidate",
        "Similarity Score", "Reason", "Suggested Action",
    ),
    "Execution_Summary": ("Metric", "Value"),
}


def write_matching_report(
    path: str | Path,
    *,
    matched: list[dict[str, Any]],
    ambiguous: list[dict[str, Any]],
    unmatched: list[dict[str, Any]],
    catalogue_not_updated: list[dict[str, Any]],
    source_validation_errors: list[dict[str, Any]],
    identifier_warnings: list[dict[str, Any]],
    attribute_incompatibilities: list[dict[str, Any]],
    stock_conversion_failures: list[dict[str, Any]],
    matching_failures: list[dict[str, Any]],
    summary: dict[str, Any],
) -> Path:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    workbook.remove(workbook.active)
    rows_by_sheet = {
        "Matched_Products": matched,
        "Ambiguous_Matches": ambiguous,
        "Unmatched_Farmer": unmatched,
        "Catalogue_Not_Updated": catalogue_not_updated,
        "Source_Data_Validation_Errors": source_validation_errors,
        "Catalogue_Identifier_Warnings": identifier_warnings,
        "Candidate_Attr_Incompat": attribute_incompatibilities,
        "Stock_Conversion_Failures": stock_conversion_failures,
        "Matching_Failures": matching_failures,
        "Execution_Summary": [{"Metric": key, "Value": value} for key, value in summary.items()],
    }

    for sheet_name, columns in SHEET_COLUMNS.items():
        worksheet = workbook.create_sheet(sheet_name)
        worksheet.append(columns)
        worksheet.freeze_panes = "A2"
        worksheet.auto_filter.ref = f"A1:{get_column_letter(len(columns))}1"
        for cell in worksheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="244062")
        for record in rows_by_sheet[sheet_name]:
            worksheet.append([_excel_value(record.get(column)) for column in columns])
        worksheet.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{max(1, worksheet.max_row)}"
        for index, column in enumerate(columns, start=1):
            values = [len(str(worksheet.cell(row, index).value or "")) for row in range(1, min(worksheet.max_row, 100) + 1)]
            width = max(12, min(42, max(values, default=10) + 2))
            worksheet.column_dimensions[get_column_letter(index)].width = width

    workbook.save(destination)
    workbook.close()
    return destination


def _excel_value(value: Any) -> Any:
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, default=str)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)
