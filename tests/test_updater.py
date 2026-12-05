from hashlib import sha256
from pathlib import Path

import pytest

from core.ingestion import read_table
from core.updater import ApprovedUpdate, update_catalogue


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
    assert after.records[0]["parent_product_name"] == before.records[0]["parent_product_name"]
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
