"""A message in the case chat (D-P7h)."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from onboarding.domain.entities._base import new_id, now
from onboarding.domain.enums import ChatRole


@dataclass(kw_only=True)
class ChatMessage:
    request_id: uuid.UUID
    role: ChatRole
    content: str
    citations: list[dict[str, Any]] | None = None
    unverified: bool = False  # D-P7i
    langsmith_trace_url: str | None = None  # P4: one trace per answer
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime = field(default_factory=now)
