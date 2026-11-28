"""One pipeline step, as shown on the live timeline (T48)."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from onboarding.domain.entities._base import new_id, now
from onboarding.domain.enums import StepStatus


@dataclass(kw_only=True)
class PipelineStep:
    email_id: uuid.UUID
    step: str
    status: StepStatus
    request_id: uuid.UUID | None = None
    detail: dict[str, Any] | None = None
    started_at: datetime = field(default_factory=now)
    finished_at: datetime | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime = field(default_factory=now)
