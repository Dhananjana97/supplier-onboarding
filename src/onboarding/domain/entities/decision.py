"""An officer decision (B20: final) on a flagged email or a request."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from onboarding.domain.entities._base import new_id, now
from onboarding.domain.enums import DecisionAction


@dataclass(kw_only=True)
class Decision:
    action: DecisionAction
    officer: str  # plain text until D-P7a
    email_id: uuid.UUID | None = None
    request_id: uuid.UUID | None = None
    note: str | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime = field(default_factory=now)
