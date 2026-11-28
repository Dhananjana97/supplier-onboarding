"""An onboarding request (one per onboarding email, B6) and its attachments."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from onboarding.domain.entities._base import new_id, now
from onboarding.domain.enums import (
    AttachmentStatus,
    ConfidenceLevel,
    RequestStatus,
    SupplierCategory,
)


@dataclass(kw_only=True)
class OnboardingRequest:
    email_id: uuid.UUID
    status: RequestStatus = RequestStatus.PENDING
    supplier_category: SupplierCategory | None = None
    confidence_score: int | None = None
    confidence_level: ConfidenceLevel | None = None
    confidence_reasons: list[str] | None = None
    langsmith_trace_url: str | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime = field(default_factory=now)


@dataclass(kw_only=True)
class Attachment:
    request_id: uuid.UUID
    filename: str
    content_type: str  # detected from the bytes
    size_bytes: int
    sha256: str
    storage_path: str
    status: AttachmentStatus = AttachmentStatus.STORED
    error: str | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime = field(default_factory=now)
