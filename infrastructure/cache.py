"""SQLite execution ledger for duplicate-import protection."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import sqlite3


class DuplicateImportError(RuntimeError):
    """Raised when an already committed import is requested again."""


@dataclass(frozen=True)
class ImportRecord:
    import_id: str
    status: str
    output_path: str | None
    updated_at: str


class ImportLedger:
    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS imports (
                    import_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    output_path TEXT,
                    updated_at TEXT NOT NULL
                )"""
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.database_path, timeout=30)

    def begin(self, import_id: str, *, override: bool = False) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT status FROM imports WHERE import_id = ?", (import_id,)
            ).fetchone()
            if row and row[0] == "completed" and not override:
                raise DuplicateImportError(f"Import {import_id} has already completed.")
            connection.execute(
                """INSERT INTO imports(import_id, status, output_path, updated_at)
                   VALUES (?, 'running', NULL, ?)
                   ON CONFLICT(import_id) DO UPDATE SET
                     status='running', output_path=NULL, updated_at=excluded.updated_at""",
                (import_id, now),
            )

    def complete(self, import_id: str, output_path: str | Path) -> None:
        self._set_status(import_id, "completed", str(output_path))

    def fail(self, import_id: str) -> None:
        self._set_status(import_id, "failed", None)

    def _set_status(self, import_id: str, status: str, output_path: str | None) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE imports SET status = ?, output_path = ?, updated_at = ? WHERE import_id = ?",
                (status, output_path, now, import_id),
            )
            if cursor.rowcount != 1:
                raise KeyError(f"Unknown import ID {import_id}.")

    def get(self, import_id: str) -> ImportRecord | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT import_id, status, output_path, updated_at FROM imports WHERE import_id = ?",
                (import_id,),
            ).fetchone()
        return ImportRecord(*row) if row else None
