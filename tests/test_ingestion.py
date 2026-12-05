from pathlib import Path

import pytest

from core.ingestion import detect_workbook_format, read_table


PROJECT_ROOT = Path(__file__).resolve().parents[1]
INPUT_DIR = PROJECT_ROOT / "data" / "input"


@pytest.mark.parametrize(
    ("filename", "sheet_name", "row_count", "columns"),
    [
        (
            "Product Details XL.xls",
            "Products",
            814,
            (
                "product_id",
                "parent_product_name",
                "child_product_name",
                "item_code",
                "price",
                "mrp_price",
                "stock",
                "quantity",
                "unit",
                "type",
                "Category",
                "Sub-category",
                "Brand",
                "Status",
            ),
        ),
        (
            "Farmer Extract XL.xls",
            "Product Orders",
            9,
            (
                "Product name",
                "Product Category",
                "Ordered Quantity",
                "Delivered Qnty",
                "Unit",
                "Cost Price",
                "Pack Size",
                "Count of Pack",
                "Sale Price",
                "MRP",
            ),
        ),
    ],
)
def test_supplied_workbook_is_read_with_expected_schema(
    filename: str,
    sheet_name: str,
    row_count: int,
    columns: tuple[str, ...],
) -> None:
    path = INPUT_DIR / filename

    assert detect_workbook_format(path) == "ooxml"
    table = read_table(path, sheet_name)

    assert table.sheet_name == sheet_name
    assert table.columns == columns
    assert len(table.records) == row_count
