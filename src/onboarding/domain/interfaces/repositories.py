"""Repository contracts (D-R1): each reads and writes one aggregate as domain entities.

Saving is explicit: `add()` stores a new entity, `update()` stores the changes made to one that
was read. Nothing is written for good until the unit of work commits (D-R2).
Lists come back in creation order unless the method says otherwise.
"""

import uuid
from collections.abc import Iterable
from typing import Protocol

from onboarding.domain.entities import (
    Attachment,
    ChatMessage,
    CheckResult,
    Decision,
    Document,
    Email,
    ExtractedField,
    Finding,
    KbChunk,
    KbSource,
    OnboardingRequest,
    Page,
    PipelineStep,
    Supplier,
)
from onboarding.domain.enums import AttachmentStatus, DocumentStatus, KbKind


class EmailRepository(Protocol):
    def get(self, email_id: uuid.UUID) -> Email | None: ...

    def id_by_message_id(self, message_id: str) -> uuid.UUID | None: ...

    def add(self, email: Email) -> None:
        """Raises `DuplicateEmail` when the Message-ID is already stored."""
        ...

    def update(self, email: Email) -> None: ...


class RequestRepository(Protocol):
    """An onboarding request and its attachments."""

    def get(self, request_id: uuid.UUID) -> OnboardingRequest | None: ...

    def id_by_email(self, email_id: uuid.UUID) -> uuid.UUID | None: ...

    def add(self, request: OnboardingRequest) -> None: ...

    def update(self, request: OnboardingRequest) -> None: ...

    def claim(self, request_id: uuid.UUID) -> bool:
        """pending → processing in one atomic change; False if someone else already has it."""
        ...

    def attachments(
        self, request_id: uuid.UUID, *, statuses: Iterable[AttachmentStatus] | None = None
    ) -> list[Attachment]: ...

    def get_attachment(self, attachment_id: uuid.UUID) -> Attachment | None: ...

    def add_attachment(self, attachment: Attachment) -> None: ...

    def update_attachment(self, attachment: Attachment) -> None: ...


class DocumentRepository(Protocol):
    """Pages read from the attachments, the documents grouped from them, and their fields."""

    def pages(self, attachment_id: uuid.UUID) -> list[Page]:
        """In page-number order."""
        ...

    def add_page(self, page: Page) -> None: ...

    def update_page(self, page: Page) -> None: ...

    def documents(
        self, request_id: uuid.UUID, *, statuses: Iterable[DocumentStatus] | None = None
    ) -> list[Document]: ...

    def get_document(self, document_id: uuid.UUID) -> Document | None: ...

    def add_document(self, document: Document) -> None: ...

    def update_document(self, document: Document) -> None: ...

    def fields(self, document_id: uuid.UUID) -> list[ExtractedField]: ...

    def get_field(self, field_id: uuid.UUID) -> ExtractedField | None: ...

    def add_field(self, field: ExtractedField) -> None: ...

    def update_field(self, field: ExtractedField) -> None: ...


class VerificationRepository(Protocol):
    """Check results and findings of a request."""

    def checks(self, request_id: uuid.UUID) -> list[CheckResult]: ...

    def add_check(self, check: CheckResult) -> None: ...

    def findings(self, request_id: uuid.UUID) -> list[Finding]: ...

    def add_finding(self, finding: Finding) -> None: ...


class DecisionRepository(Protocol):
    def for_request(self, request_id: uuid.UUID) -> list[Decision]: ...

    def add(self, decision: Decision) -> None: ...


class SupplierRepository(Protocol):
    def get(self, supplier_id: uuid.UUID) -> Supplier | None: ...

    def all(self) -> list[Supplier]:
        """By name, then id."""
        ...

    def count(self) -> int: ...

    def add(self, supplier: Supplier) -> None: ...

    def update(self, supplier: Supplier) -> None: ...


class KnowledgeBaseRepository(Protocol):
    """Policy sections and supplier records, with their embeddings. Search is a read-model query
    (D-R3), not part of this repository."""

    def source(self, kind: KbKind) -> KbSource | None: ...

    def save_source(self, source: KbSource) -> None:
        """Adds or replaces the source record for its kind."""
        ...

    def replace_chunks(self, kind: KbKind, chunks: list[KbChunk]) -> None:
        """Deletes every chunk of this kind, then adds these."""
        ...

    def chunks(self, kind: KbKind) -> list[KbChunk]:
        """Without their embeddings."""
        ...

    def chunk(self, kind: KbKind, ref: str) -> KbChunk | None: ...

    def add_chunk(self, chunk: KbChunk) -> None: ...

    def update_chunk(self, chunk: KbChunk) -> None:
        """Saves title, text and embedding; the embedding must be set."""
        ...


class StepRepository(Protocol):
    """Pipeline steps shown on the live timeline (T48)."""

    def get(self, step_id: uuid.UUID) -> PipelineStep | None: ...

    def for_email(self, email_id: uuid.UUID) -> list[PipelineStep]: ...

    def add(self, step: PipelineStep) -> None: ...

    def update(self, step: PipelineStep) -> None: ...


class ChatRepository(Protocol):
    def get(self, message_id: uuid.UUID) -> ChatMessage | None: ...

    def for_request(self, request_id: uuid.UUID) -> list[ChatMessage]: ...

    def add(self, message: ChatMessage) -> None: ...
