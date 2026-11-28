"""What the read-model queries return."""

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class SearchHit:
    ref: str
    title: str | None
    text: str
    score: float


@dataclass(frozen=True)
class ChunkText:
    id: uuid.UUID
    ref: str
    title: str | None
    text: str
