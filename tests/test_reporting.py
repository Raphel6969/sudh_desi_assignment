from openpyxl import load_workbook

from reporting.excel_reports import write_matching_report


def test_validation_report_populates_readable_columns(tmp_path) -> None:
    path = tmp_path / "report.xlsx"
    write_matching_report(
        path,
        matched=[],
        ambiguous=[],
        unmatched=[],
        catalogue_not_updated=[],
        validation_errors=[
            {
                "Source": "catalogue",
                "Row": 17,
                "Field": "product_id",
                "Code": "duplicate_identifier",
                "Severity": "warning",
                "Message": "Identifier occurs twice.",
            }
        ],
        summary={"auto_match_count": 0},
    )

    workbook = load_workbook(path, read_only=True, data_only=True)
    row = next(workbook["Data_Validation_Errors"].iter_rows(min_row=2, values_only=True))
    workbook.close()
    assert row == ("catalogue", 17, "product_id", "duplicate_identifier", "warning", "Identifier occurs twice.")
