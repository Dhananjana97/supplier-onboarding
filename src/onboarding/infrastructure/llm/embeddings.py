"""Text embeddings behind a small interface (OpenAI text-embedding-3-small, T7, T91).

Callers pass text that is already redacted where it can hold bank details (T72): KB chunks carry
no IBAN (D-P5c, checked by the loader) and search queries are redacted before they get here.
"""

from functools import lru_cache
from typing import Any, Protocol

from openai import OpenAI

from onboarding.infrastructure.config import Settings, get_settings

BATCH_SIZE = 256


class Embedder(Protocol):
    dimensions: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class OpenAIEmbedder:
    def __init__(self, settings: Settings, client: Any | None = None):
        self._model = settings.embedding_model
        self.dimensions = settings.embedding_dimensions
        self._client = client or OpenAI(api_key=settings.openai_api_key)

    def _embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), BATCH_SIZE):
            batch = [t if t.strip() else " " for t in texts[start : start + BATCH_SIZE]]
            result = self._client.embeddings.create(
                model=self._model, input=batch, dimensions=self.dimensions
            )
            vectors.extend(d.embedding for d in sorted(result.data, key=lambda d: d.index))
        for v in vectors:
            if len(v) != self.dimensions:
                raise ValueError(f"expected {self.dimensions} dimensions, got {len(v)}")
        return vectors

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts) if texts else []

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text])[0]


@lru_cache
def get_embedder() -> Embedder:
    return OpenAIEmbedder(get_settings())
