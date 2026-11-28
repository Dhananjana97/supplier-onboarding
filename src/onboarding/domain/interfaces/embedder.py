"""The text-embedding contract (T91). Callers pass text already redacted where it can hold bank
details (T72)."""

from typing import Protocol


class Embedder(Protocol):
    dimensions: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...
