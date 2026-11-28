"""Read-model query contracts (D-R3)."""

import uuid
from typing import Protocol

from onboarding.application.queries.dtos import (
    AttachmentFile,
    CaseData,
    ChunkText,
    EmailView,
    InboxRow,
    NavCounts,
    QueueSummary,
    StepRow,
)
from onboarding.domain.enums import KbKind


class KnowledgeSearch(Protocol):
    """The two candidate lists of the hybrid search (D-P5a). Merging them (RRF) and redacting the
    query before it is embedded happen in the application, not here."""

    def nearest(self, kind: KbKind, vector: list[float], limit: int) -> list[uuid.UUID]:
        """Chunk ids by cosine distance to the vector, closest first."""
        ...

    def matching(self, kind: KbKind, terms: list[str], limit: int) -> list[uuid.UUID]:
        """Chunk ids whose full-text index matches any term, best rank first."""
        ...

    def chunks(self, ids: list[uuid.UUID]) -> dict[uuid.UUID, ChunkText]: ...


class InboxQueries(Protocol):
    def rows(
        self, *, limit: int = 200, status: str | None = None, queue: str | None = None
    ) -> list[InboxRow]:
        """Newest first, optionally filtered by email status and / or request queue (D-P8i)."""
        ...

    def nav_counts(self) -> NavCounts: ...


class DashboardQueries(Protocol):
    def queue(self, status: str, newest: int) -> QueueSummary: ...

    def count(self, statuses: list[str]) -> int:
        """Requests in any of these statuses."""
        ...


class EmailLiveQueries(Protocol):
    def email(self, email_id: uuid.UUID) -> EmailView | None: ...

    def steps(self, email_id: uuid.UUID) -> list[StepRow]:
        """In start order."""
        ...

    def attachment(self, email_id: uuid.UUID, attachment_id: uuid.UUID) -> AttachmentFile | None:
        """The attachment, only if it belongs to this email's request; otherwise None."""
        ...


class CaseQueries(Protocol):
    def case(self, request_id: uuid.UUID) -> CaseData | None: ...
