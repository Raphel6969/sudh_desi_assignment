"""Batched semantic embeddings and cosine similarity."""

from __future__ import annotations

from math import sqrt
import time
from typing import Any, Iterable

from infrastructure.embedding_store import EmbeddingStore
from infrastructure.model_manager import LocalModelManager


def cosine_similarity(left: Iterable[float], right: Iterable[float]) -> float:
    left_values = [float(value) for value in left]
    right_values = [float(value) for value in right]
    if len(left_values) != len(right_values):
        raise ValueError("Embedding dimensions do not match.")
    left_norm = sqrt(sum(value * value for value in left_values))
    right_norm = sqrt(sum(value * value for value in right_values))
    if left_norm == 0 or right_norm == 0:
        raise ValueError("Cosine similarity is undefined for a zero vector.")
    return sum(a * b for a, b in zip(left_values, right_values)) / (left_norm * right_norm)


def normalize_cosine_score(value: float) -> float:
    """Map cosine similarity to a nonnegative 0–100 ranking signal."""

    return max(0.0, min(100.0, float(value) * 100.0))


class SemanticMatcher:
    """Encode batches through a local model, reusing a persistent cache."""

    def __init__(
        self,
        model_manager: LocalModelManager | None,
        cache: EmbeddingStore,
        *,
        model_version: str,
        encoder: Any | None = None,
    ) -> None:
        if not model_version.strip():
            raise ValueError("model_version is required for embedding cache identity.")
        self.model_manager = model_manager
        self.cache = cache
        self.model_version = model_version
        self.encoder = encoder
        self.cache_hits = 0
        self.cache_misses = 0
        self.embedding_seconds = 0.0

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float] | None] = [None] * len(texts)
        missing_indices: list[int] = []
        missing_texts: list[str] = []
        for index, text in enumerate(texts):
            cached = self.cache.get(text, self.model_version)
            if cached is None:
                self.cache_misses += 1
                missing_indices.append(index)
                missing_texts.append(text)
            else:
                self.cache_hits += 1
                vectors[index] = cached

        if missing_texts:
            encoder = self.encoder
            if encoder is None:
                if self.model_manager is None:
                    raise RuntimeError("Semantic model manager is not configured.")
                encoder = self.model_manager.model
            started = time.perf_counter()
            generated = encoder.encode(
                missing_texts,
                convert_to_numpy=True,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
            self.embedding_seconds += time.perf_counter() - started
            generated_vectors = generated.tolist() if hasattr(generated, "tolist") else generated
            if len(generated_vectors) != len(missing_texts):
                raise ValueError("Embedding model returned an unexpected batch size.")
            for index, text, vector in zip(missing_indices, missing_texts, generated_vectors):
                normalized = [float(value) for value in vector]
                self.cache.put(text, self.model_version, normalized)
                vectors[index] = normalized

        return [vector for vector in vectors if vector is not None]

    def rank(self, query: str, candidates: list[str]) -> list[tuple[str, float]]:
        texts = [query, *candidates]
        vectors = self.embed_many(texts)
        query_vector = vectors[0]
        return sorted(
            [
                (candidate, cosine_similarity(query_vector, vector))
                for candidate, vector in zip(candidates, vectors[1:])
            ],
            key=lambda item: item[1],
            reverse=True,
        )
