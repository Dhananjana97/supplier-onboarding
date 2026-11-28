"""What was read from the attachments: pages, the documents grouped from them (T35), and the
fields extracted from each document."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from onboarding.domain.entities._base import new_id, now
from onboarding.domain.enums import DocType, DocumentStatus


@dataclass(kw_only=True)
class Page:
    attachment_id: uuid.UUID
    page_number: int
    markdown: str | None = None
    image_path: str | None = None
    doc_type: DocType | None = None
    classification_confidence: float | None = None
    classification_reason: str | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime = field(default_factory=now)


@dataclass(kw_only=True)
class Document:
    request_id: uuid.UUID
    attachment_id: uuid.UUID
    doc_type: DocType
    first_page: int
    last_page: int
    classification_confidence: float | None = None
    status: DocumentStatus = DocumentStatus.PENDING
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime = field(default_factory=now)


@dataclass(kw_only=True)
class ExtractedField:
    document_id: uuid.UUID
    name: str
    value: str | None = None  # as extracted; None = not found (R19)
    normalised_value: Any | None = None
    confidence: float | None = None
    source_quote: str | None = None
    page_number: int | None = None
    # Officer correction (B35): the original value above is never overwritten
    corrected_value: str | None = None
    corrected_by: str | None = None
    corrected_at: datetime | None = None
    correction_note: str | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime = field(default_factory=now)
