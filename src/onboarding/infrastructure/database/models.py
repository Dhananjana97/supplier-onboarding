"""SQLAlchemy ORM models — the approved data model (D-P1d, T56).

Status columns store the domain enum *values* as strings (not native Postgres enums), so adding a
status later needs no enum migration.
"""

import uuid
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, Computed, DateTime, Enum, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from onboarding.domain.enums import (
    AttachmentStatus,
    ChatRole,
    CheckOutcome,
    CitationKind,
    ConfidenceLevel,
    DecisionAction,
    DocType,
    DocumentStatus,
    EmailStatus,
    FindingSource,
    GateMethod,
    KbKind,
    RequestStatus,
    RiskCategory,
    Severity,
    StepStatus,
    SupplierCategory,
    SupplierStatus,
)
from onboarding.infrastructure.database.connection import Base

EMBEDDING_DIMENSIONS = 1536  # T91 (OpenAI text-embedding-3-small) — changing it needs a migration

JsonType = JSON().with_variant(JSONB(), "postgresql")


def _enum(enum_cls: type[StrEnum]) -> Enum:
    return Enum(
        enum_cls,
        native_enum=False,
        create_constraint=False,
        length=32,
        values_callable=lambda e: [m.value for m in e],
    )


class _Entity(Base):
    __abstract__ = True

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # set in Python too, so rows created in one transaction keep their order (now() is per
    # transaction in Postgres); the server default covers rows inserted outside the ORM
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Email(_Entity):
    __tablename__ = "email"

    message_id: Mapped[str] = mapped_column(String(998), unique=True)
    from_address: Mapped[str] = mapped_column(String(320))
    to_address: Mapped[str | None] = mapped_column(String(320))
    subject: Mapped[str | None] = mapped_column(Text)
    body_text: Mapped[str | None] = mapped_column(Text)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    raw_path: Mapped[str] = mapped_column(String(500))
    status: Mapped[EmailStatus] = mapped_column(_enum(EmailStatus), default=EmailStatus.RECEIVED)
    status_reason: Mapped[str | None] = mapped_column(Text)
    gate_method: Mapped[GateMethod | None] = mapped_column(_enum(GateMethod))

    request: Mapped["OnboardingRequest | None"] = relationship(back_populates="email")
    steps: Mapped[list["PipelineStep"]] = relationship(back_populates="email")


class OnboardingRequest(_Entity):
    __tablename__ = "onboarding_request"

    email_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("email.id"), unique=True)
    status: Mapped[RequestStatus] = mapped_column(
        _enum(RequestStatus), default=RequestStatus.PENDING, index=True
    )
    supplier_category: Mapped[SupplierCategory | None] = mapped_column(_enum(SupplierCategory))
    confidence_score: Mapped[int | None]
    confidence_level: Mapped[ConfidenceLevel | None] = mapped_column(_enum(ConfidenceLevel))
    confidence_reasons: Mapped[list[str] | None] = mapped_column(JsonType)
    langsmith_trace_url: Mapped[str | None] = mapped_column(String(500))

    email: Mapped[Email] = relationship(back_populates="request")
    attachments: Mapped[list["Attachment"]] = relationship(
        back_populates="request", cascade="all, delete-orphan"
    )
    documents: Mapped[list["Document"]] = relationship(
        back_populates="request", cascade="all, delete-orphan"
    )
    check_results: Mapped[list["CheckResult"]] = relationship(
        back_populates="request", cascade="all, delete-orphan"
    )
    findings: Mapped[list["Finding"]] = relationship(
        back_populates="request", cascade="all, delete-orphan"
    )
    steps: Mapped[list["PipelineStep"]] = relationship(back_populates="request")
    decisions: Mapped[list["Decision"]] = relationship(back_populates="request")
    chat_messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="request", cascade="all, delete-orphan", order_by="ChatMessage.created_at"
    )


class Attachment(_Entity):
    __tablename__ = "attachment"

    request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("onboarding_request.id", ondelete="CASCADE"), index=True
    )
    filename: Mapped[str] = mapped_column(String(500))
    content_type: Mapped[str] = mapped_column(String(200))  # detected from the bytes
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    storage_path: Mapped[str] = mapped_column(String(500))
    status: Mapped[AttachmentStatus] = mapped_column(
        _enum(AttachmentStatus), default=AttachmentStatus.STORED
    )
    error: Mapped[str | None] = mapped_column(Text)

    request: Mapped[OnboardingRequest] = relationship(back_populates="attachments")
    pages: Mapped[list["Page"]] = relationship(
        back_populates="attachment", cascade="all, delete-orphan", order_by="Page.page_number"
    )


class Page(_Entity):
    __tablename__ = "page"

    attachment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("attachment.id", ondelete="CASCADE"), index=True
    )
    page_number: Mapped[int]
    markdown: Mapped[str | None] = mapped_column(Text)
    image_path: Mapped[str | None] = mapped_column(String(500))
    doc_type: Mapped[DocType | None] = mapped_column(_enum(DocType))
    classification_confidence: Mapped[float | None]
    classification_reason: Mapped[str | None] = mapped_column(Text)

    attachment: Mapped[Attachment] = relationship(back_populates="pages")


class Document(_Entity):
    __tablename__ = "document"

    request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("onboarding_request.id", ondelete="CASCADE"), index=True
    )
    attachment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("attachment.id", ondelete="CASCADE")
    )
    doc_type: Mapped[DocType] = mapped_column(_enum(DocType))
    first_page: Mapped[int]
    last_page: Mapped[int]
    classification_confidence: Mapped[float | None]
    status: Mapped[DocumentStatus] = mapped_column(
        _enum(DocumentStatus), default=DocumentStatus.PENDING
    )

    request: Mapped[OnboardingRequest] = relationship(back_populates="documents")
    attachment: Mapped[Attachment] = relationship()
    fields: Mapped[list["ExtractedField"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )


class ExtractedField(_Entity):
    __tablename__ = "extracted_field"

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))
    value: Mapped[str | None] = mapped_column(Text)  # as extracted; null = not found (R19)
    normalised_value: Mapped[Any | None] = mapped_column(JsonType)
    confidence: Mapped[float | None]
    source_quote: Mapped[str | None] = mapped_column(Text)
    page_number: Mapped[int | None]
    # Officer correction (B35) — the original value above is never overwritten
    corrected_value: Mapped[str | None] = mapped_column(Text)
    corrected_by: Mapped[str | None] = mapped_column(String(200))
    corrected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    correction_note: Mapped[str | None] = mapped_column(Text)

    document: Mapped[Document] = relationship(back_populates="fields")


class CheckResult(_Entity):
    __tablename__ = "check_result"

    request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("onboarding_request.id", ondelete="CASCADE"), index=True
    )
    check_name: Mapped[str] = mapped_column(String(100))
    outcome: Mapped[CheckOutcome] = mapped_column(_enum(CheckOutcome))
    detail: Mapped[str | None] = mapped_column(Text)

    request: Mapped[OnboardingRequest] = relationship(back_populates="check_results")


class Finding(_Entity):
    __tablename__ = "finding"

    request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("onboarding_request.id", ondelete="CASCADE"), index=True
    )
    source: Mapped[FindingSource] = mapped_column(_enum(FindingSource))
    risk_category: Mapped[RiskCategory] = mapped_column(_enum(RiskCategory))
    severity: Mapped[Severity] = mapped_column(_enum(Severity))
    message: Mapped[str] = mapped_column(Text)
    citation_kind: Mapped[CitationKind | None] = mapped_column(_enum(CitationKind))
    citation_ref: Mapped[str | None] = mapped_column(String(200))
    citation_text: Mapped[str | None] = mapped_column(Text)

    request: Mapped[OnboardingRequest] = relationship(back_populates="findings")


class PipelineStep(_Entity):
    __tablename__ = "pipeline_step"

    email_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("email.id"), index=True)
    request_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("onboarding_request.id"), index=True
    )
    step: Mapped[str] = mapped_column(String(100))
    status: Mapped[StepStatus] = mapped_column(_enum(StepStatus))
    detail: Mapped[dict[str, Any] | None] = mapped_column(JsonType)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    email: Mapped[Email] = relationship(back_populates="steps")
    request: Mapped[OnboardingRequest | None] = relationship(back_populates="steps")


class Decision(_Entity):
    __tablename__ = "decision"

    email_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("email.id"))
    request_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("onboarding_request.id"))
    action: Mapped[DecisionAction] = mapped_column(_enum(DecisionAction))
    officer: Mapped[str] = mapped_column(String(200))  # plain text until D-P7a
    note: Mapped[str | None] = mapped_column(Text)

    request: Mapped[OnboardingRequest | None] = relationship(back_populates="decisions")


class Supplier(_Entity):
    __tablename__ = "supplier"

    name: Mapped[str] = mapped_column(String(300))
    registration_number: Mapped[str | None] = mapped_column(String(100), index=True)
    vat_number: Mapped[str | None] = mapped_column(String(50), index=True)
    country: Mapped[str | None] = mapped_column(String(2))  # ISO 3166-1 alpha-2
    category: Mapped[SupplierCategory | None] = mapped_column(_enum(SupplierCategory))
    iban: Mapped[str | None] = mapped_column(String(34), index=True)
    account_holder: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[SupplierStatus] = mapped_column(
        _enum(SupplierStatus), default=SupplierStatus.ACTIVE
    )
    onboarded_on: Mapped[date | None]
    source_request_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("onboarding_request.id"))


class KbChunk(_Entity):
    __tablename__ = "kb_chunk"

    kind: Mapped[KbKind] = mapped_column(_enum(KbKind), index=True)
    ref: Mapped[str] = mapped_column(String(200))  # e.g. "§4.2" or a supplier id
    title: Mapped[str | None] = mapped_column(String(300))
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    # D-P5a/a3: full-text side of the hybrid search, `simple` config (exact tokens)
    search: Mapped[str | None] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('simple', coalesce(title, '') || ' ' || text)", persisted=True),
    )

    __table_args__ = (Index("ix_kb_chunk_search", "search", postgresql_using="gin"),)


class KbSource(Base):
    """What was last loaded into the knowledge base, per kind (D-P5d: skip when unchanged)."""

    __tablename__ = "kb_source"

    kind: Mapped[KbKind] = mapped_column(_enum(KbKind), primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64))
    loaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ChatMessage(_Entity):
    __tablename__ = "chat_message"

    request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("onboarding_request.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[ChatRole] = mapped_column(_enum(ChatRole))
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list[dict[str, Any]] | None] = mapped_column(JsonType)
    unverified: Mapped[bool] = mapped_column(default=False, server_default="false")  # D-P7i
    langsmith_trace_url: Mapped[str | None] = mapped_column(String(500))  # P4: one trace per answer

    request: Mapped[OnboardingRequest] = relationship(back_populates="chat_messages")
