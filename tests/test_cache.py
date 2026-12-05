from infrastructure.embedding_store import EmbeddingStore
from matching.semantic import SemanticMatcher, cosine_similarity


class FakeEncoder:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def encode(self, texts, **kwargs):
        self.calls.append(list(texts))
        return [[float(len(text)), 1.0] for text in texts]


def test_embedding_cache_persists_and_uses_model_version(tmp_path) -> None:
    database = tmp_path / "cache.sqlite"
    store = EmbeddingStore(database)
    store.put("yellow capsicum", "model-v1", [0.25, 0.75])

    assert EmbeddingStore(database).get("yellow capsicum", "model-v1") == [0.25, 0.75]
    assert EmbeddingStore(database).get("yellow capsicum", "model-v2") is None
    assert EmbeddingStore(database).get("red capsicum", "model-v1") is None


def test_batch_embedding_uses_cache_and_encodes_only_misses(tmp_path) -> None:
    cache = EmbeddingStore(tmp_path / "embeddings.sqlite")
    encoder = FakeEncoder()
    matcher = SemanticMatcher(None, cache, model_version="test-v1", encoder=encoder)

    first = matcher.embed_many(["palak", "mint leaves"])
    second = matcher.embed_many(["palak", "mint leaves"])

    assert first == second
    assert encoder.calls == [["palak", "mint leaves"]]
    assert matcher.cache_hits == 2
    assert matcher.cache_misses == 2


def test_cosine_similarity_and_dimension_validation() -> None:
    assert cosine_similarity([1, 0], [1, 0]) == 1
    try:
        cosine_similarity([1], [1, 2])
    except ValueError as error:
        assert "dimensions" in str(error)
    else:
        raise AssertionError("Mismatched embedding dimensions should fail.")
