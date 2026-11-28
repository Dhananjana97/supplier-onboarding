"""Text embeddings behind a small interface (Voyage AI by default, T7, T54)."""

from functools import lru_cache
from typing import Any, Protocol

import voyageai

from onboarding.infrastructure.config import Settings, get_settings

BATCH_SIZE = 128


class Embedder(Protocol):
    dimensions: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class VoyageEmbedder:
    def __init__(self, settings: Settings, client: Any | None = None):
        self._model = settings.embedding_model
        self.dimensions = settings.embedding_dimensions
        self._client = client or voyageai.Client(api_key=settings.voyage_api_key)

    def _embed(self, texts: list[str], input_type: str) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), BATCH_SIZE):
            result = self._client.embed(
                texts[start : start + BATCH_SIZE],
                model=self._model,
                input_type=input_type,
                output_dimension=self.dimensions,
            )
            vectors.extend(result.embeddings)
        for v in vectors:
            if len(v) != self.dimensions:
                raise ValueError(f"expected {self.dimensions} dimensions, got {len(v)}")
        return vectors

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts, "document") if texts else []

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text], "query")[0]


@lru_cache
def get_embedder() -> Embedder:
    return VoyageEmbedder(get_settings())
