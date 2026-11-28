"""An email as received (T28): the source of every case."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from onboarding.domain.entities._base import new_id, now
from onboarding.domain.enums import EmailStatus, GateMethod


@dataclass(kw_only=True)
class Email:
    message_id: str
    from_address: str
    raw_path: str
    to_address: str | None = None
    subject: str | None = None
    body_text: str | None = None
    received_at: datetime | None = None
    status: EmailStatus = EmailStatus.RECEIVED
    status_reason: str | None = None
    gate_method: GateMethod | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime = field(default_factory=now)
