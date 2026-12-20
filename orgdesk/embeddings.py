"""Turn text into vectors.

FastEmbedEmbedder runs BAAI/bge-small-en-v1.5 locally (no API key, no cost).
HashEmbedder is a crude bag-of-words hash used only in tests, so tests need no model download.
"""
import hashlib
import math
import re
from typing import Protocol


class Embedder(Protocol):
    dim: int

    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class FastEmbedEmbedder:
    def __init__(self, model_name: str, dim: int):
        from fastembed import TextEmbedding  # imported here so tests don't need the model

        self.model = TextEmbedding(model_name)
        self.dim = dim

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self.model.passage_embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        # bge models want a short instruction in front of queries; query_embed adds it.
        return next(iter(self.model.query_embed(text))).tolist()


class HashEmbedder:
    """Each word is hashed to a dimension. Same words, similar vectors. Only for tests."""

    def __init__(self, dim: int = 384):
        self.dim = dim

    def _embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            h = int.from_bytes(hashlib.sha256(word.encode()).digest()[:8], "big")
            vec[h % self.dim] += 1.0 if (h >> 63) == 0 else -1.0
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


def make_embedder(provider: str, model_name: str, dim: int) -> Embedder:
    if provider == "fastembed":
        return FastEmbedEmbedder(model_name, dim)
    if provider == "hash":
        return HashEmbedder(dim)
    raise ValueError(f"Unknown EMBEDDINGS_PROVIDER: {provider}")
