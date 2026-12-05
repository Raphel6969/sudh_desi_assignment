"""Persistent, model-versioned embedding cache backed by SQLite."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import sqlite3
import struct
from typing import Iterable


class EmbeddingStore:
    """Store vectors by content hash and model version."""

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS embeddings (
                    cache_key TEXT PRIMARY KEY,
                    content_hash TEXT NOT NULL,
                    model_version TEXT NOT NULL,
                    dimensions INTEGER NOT NULL,
                    vector BLOB NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )"""
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.database_path)

    @staticmethod
    def content_hash(text: str) -> str:
        return sha256(text.encode("utf-8")).hexdigest()

    @staticmethod
    def cache_key(content_hash: str, model_version: str) -> str:
        return sha256(f"{model_version}\0{content_hash}".encode("utf-8")).hexdigest()

    def get(self, text: str, model_version: str) -> list[float] | None:
        content_hash = self.content_hash(text)
        key = self.cache_key(content_hash, model_version)
        with self._connect() as connection:
            row = connection.execute(
                "SELECT content_hash, model_version, dimensions, vector FROM embeddings WHERE cache_key = ?",
                (key,),
            ).fetchone()
        if row is None or row[0] != content_hash or row[1] != model_version:
            return None
        dimensions = int(row[2])
        return list(struct.unpack(f"<{dimensions}f", row[3]))

    def put(self, text: str, model_version: str, vector: Iterable[float]) -> None:
        values = [float(value) for value in vector]
        if not values:
            raise ValueError("Embedding vectors cannot be empty.")
        content_hash = self.content_hash(text)
        key = self.cache_key(content_hash, model_version)
        blob = struct.pack(f"<{len(values)}f", *values)
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO embeddings
                   (cache_key, content_hash, model_version, dimensions, vector)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(cache_key) DO UPDATE SET
                     content_hash=excluded.content_hash,
                     model_version=excluded.model_version,
                     dimensions=excluded.dimensions,
                     vector=excluded.vector""",
                (key, content_hash, model_version, len(values), blob),
            )
