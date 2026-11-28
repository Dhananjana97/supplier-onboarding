"""Read-model query contracts (D-R3)."""

import uuid
from typing import Protocol

from onboarding.application.queries.dtos import ChunkText
from onboarding.domain.enums import KbKind


class KnowledgeSearch(Protocol):
    """The two candidate lists of the hybrid search (D-P5a). Merging them (RRF) and redacting the
    query before it is embedded happen in the application, not here."""

    def nearest(self, kind: KbKind, vector: list[float], limit: int) -> list[uuid.UUID]:
        """Chunk ids by cosine distance to the vector, closest first."""
        ...

    def matching(self, kind: KbKind, terms: list[str], limit: int) -> list[uuid.UUID]:
        """Chunk ids whose full-text index matches any term, best rank first."""
        ...

    def chunks(self, ids: list[uuid.UUID]) -> dict[uuid.UUID, ChunkText]: ...
