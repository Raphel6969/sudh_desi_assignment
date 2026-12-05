import sys

import main
from infrastructure.cache import DuplicateImportError


def test_duplicate_import_cli_explains_override_flag(monkeypatch, capsys) -> None:
    monkeypatch.setattr(sys, "argv", ["main.py"])
    monkeypatch.setattr(
        main,
        "reconcile",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            DuplicateImportError("Import abc has already completed.")
        ),
    )

    assert main.main() == 2
    captured = capsys.readouterr()
    assert "Import abc has already completed." in captured.err
    assert "--override-import" in captured.err
