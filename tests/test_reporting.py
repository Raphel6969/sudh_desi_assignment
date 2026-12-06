from openpyxl import load_workbook

from reporting.excel_reports import write_matching_report


def test_validation_report_separates_source_errors_and_identifier_warnings(tmp_path) -> None:
    path = tmp_path / "report.xlsx"
    write_matching_report(
        path,
        matched=[],
        ambiguous=[],
        unmatched=[],
        catalogue_not_updated=[],
        source_validation_errors=[
            {
                "Source": "catalogue",
                "Row": 17,
                "Field": "product_id",
                "Code": "duplicate_identifier",
                "Severity": "warning",
                "Message": "Identifier occurs twice.",
            }
        ],
        identifier_warnings=[
            {
                "Catalogue Rows": "17, 18",
                "Field": "product_id",
                "Identifier": "DUP",
                "Occurrences": 2,
                "Message": "Identifier occurs twice.",
            }
        ],
        attribute_incompatibilities=[],
        stock_conversion_failures=[],
        matching_failures=[],
        summary={"auto_approved_count": 0},
    )

    workbook = load_workbook(path, read_only=True, data_only=True)
    row = next(workbook["Source_Data_Validation_Errors"].iter_rows(min_row=2, values_only=True))
    warning = next(workbook["Catalogue_Identifier_Warnings"].iter_rows(min_row=2, values_only=True))
    workbook.close()
    assert row == ("catalogue", 17, "product_id", "duplicate_identifier", "warning", "Identifier occurs twice.")
    assert warning == ("17, 18", "product_id", "DUP", 2, "Identifier occurs twice.")
