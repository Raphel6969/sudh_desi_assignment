"""Load a configured Sentence Transformer from a local model directory."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any


class LocalModelUnavailable(RuntimeError):
    """Raised when semantic matching cannot load its local model safely."""


class LocalModelManager:
    def __init__(self, model_path: str | Path, *, device: str = "cpu") -> None:
        self.model_path = Path(model_path)
        self.device = device
        self._model: Any | None = None

    @classmethod
    def discover(
        cls,
        project_root: str | Path,
        *,
        model_name: str = "sentence-transformers/all-MiniLM-L6-v2",
        device: str = "cpu",
    ) -> "LocalModelManager":
        """Find a local model path without requesting a network download."""

        configured = os.environ.get("PRODUCT_RECONCILER_MODEL_PATH")
        if configured:
            return cls(configured, device=device)

        local_name = model_name.rsplit("/", 1)[-1]
        project_path = Path(project_root) / "data" / "models" / local_name
        if project_path.is_dir():
            return cls(project_path, device=device)

        cache_root = Path.home() / ".cache" / "huggingface" / "hub"
        repo_cache = cache_root / ("models--" + model_name.replace("/", "--"))
        ref_path = repo_cache / "refs" / "main"
        if ref_path.is_file():
            revision = ref_path.read_text(encoding="utf-8").strip()
            snapshot = repo_cache / "snapshots" / revision
            if snapshot.is_dir():
                return cls(snapshot, device=device)

        return cls(project_path, device=device)

    def load(self) -> Any:
        if not self.model_path.is_dir():
            raise LocalModelUnavailable(
                f"Local semantic model directory does not exist: {self.model_path}"
            )
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as error:
            raise LocalModelUnavailable(
                "sentence-transformers is not installed; semantic matching is unavailable."
            ) from error

        try:
            self._model = SentenceTransformer(str(self.model_path), device=self.device)
        except Exception as error:
            raise LocalModelUnavailable(
                f"Could not load the local model at {self.model_path}: {error}"
            ) from error
        return self._model

    @property
    def model(self) -> Any:
        return self._model if self._model is not None else self.load()
