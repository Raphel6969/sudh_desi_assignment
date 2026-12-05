import pytest

from infrastructure.cache import DuplicateImportError, ImportLedger


def test_ledger_blocks_duplicate_completed_import_and_allows_override(tmp_path) -> None:
    ledger = ImportLedger(tmp_path / "ledger.sqlite")
    ledger.begin("hash-1")
    ledger.complete("hash-1", tmp_path / "output.xlsx")

    with pytest.raises(DuplicateImportError):
        ledger.begin("hash-1")
    ledger.begin("hash-1", override=True)
    assert ledger.get("hash-1").status == "running"
