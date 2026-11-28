"""The knowledge base the agent and the chat search: policy sections and supplier records."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from onboarding.domain.entities._base import new_id, now
from onboarding.domain.enums import KbKind


@dataclass(kw_only=True)
class KbChunk:
    kind: KbKind
    ref: str  # e.g. "§4.2" or a supplier id
    text: str
    title: str | None = None
    embedding: list[float] | None = None  # None when read back without it
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime = field(default_factory=now)


@dataclass(kw_only=True)
class KbSource:
    """What was last loaded, per kind (D-P5d: skip when unchanged)."""

    kind: KbKind
    sha256: str
    loaded_at: datetime = field(default_factory=now)
