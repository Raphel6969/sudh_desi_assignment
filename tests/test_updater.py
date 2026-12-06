from hashlib import sha256
from pathlib import Path

import pytest

from core.ingestion import read_table
from core.updater import EDITABLE_COLUMNS, ApprovedUpdate, update_catalogue


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT_ROOT / "data" / "input" / "Product Details XL.xls"


def test_updater_changes_only_allowed_cells_and_preserves_source(tmp_path) -> None:
    original_hash = sha256(SOURCE.read_bytes()).hexdigest()
    output = tmp_path / "Updated_Product_Catalogue.xlsx"
    before = read_table(SOURCE, "Products")

    update_catalogue(
        SOURCE,
        output,
        [ApprovedUpdate(2, {"price": 123.5, "mrp_price": 140, "stock": 12})],
    )

    after = read_table(output, "Products")
    assert output.is_file()
    assert after.records[0]["price"] == 123.5
    assert after.records[0]["mrp_price"] == 140
    assert after.records[0]["stock"] == 12
    changed_rows = set()
    for row_number, original, updated in zip(before.row_numbers, before.records, after.records):
        changed_columns = {
            column for column in before.columns
            if original.get(column) != updated.get(column)
        }
        if changed_columns:
            changed_rows.add(row_number)
            assert changed_columns <= EDITABLE_COLUMNS
        if row_number != 2:
            assert not changed_columns
        for column in set(before.columns) - EDITABLE_COLUMNS:
            assert original.get(column) == updated.get(column)
    assert changed_rows == {2}
    assert sha256(SOURCE.read_bytes()).hexdigest() == original_hash


def test_updater_rejects_protected_columns_and_duplicate_rows(tmp_path) -> None:
    output = tmp_path / "out.xlsx"
    with pytest.raises(ValueError, match="protected columns"):
        update_catalogue(SOURCE, output, [ApprovedUpdate(2, {"Status": 0})])
    with pytest.raises(ValueError, match="one approved update"):
        update_catalogue(
            SOURCE,
            output,
            [ApprovedUpdate(2, {"price": 1}), ApprovedUpdate(2, {"stock": 1})],
        )
