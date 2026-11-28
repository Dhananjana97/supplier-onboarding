"""What the read-model queries return."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, TypedDict


@dataclass(frozen=True)
class SearchHit:
    ref: str
    title: str | None
    text: str
    score: float


@dataclass(frozen=True)
class ChunkText:
    id: uuid.UUID
    ref: str
    title: str | None
    text: str


# ── page read models (D-R3, D-R15: TypedDicts, so templates read them as before) ──────────────
# Status values are the enum values as strings, as the templates compare and label them.


class InboxRow(TypedDict):
    id: uuid.UUID
    received_at: datetime
    sender: str
    subject: str
    status: str
    reason: str | None
    gate_method: str | None
    request_status: str | None
    request_id: uuid.UUID | None
    confidence: int | None


class NavCounts(TypedDict):
    needs_attention: int
    high_risk: int
    flagged: int


class QueueCase(TypedDict):
    id: uuid.UUID
    subject: str
    sender: str
    confidence: int | None
    at: datetime


class QueueSummary(TypedDict):
    count: int
    cases: list[QueueCase]  # newest first


class DecisionRow(TypedDict):
    action: str
    officer: str
    note: str | None
    at: datetime


class EmailView(TypedDict):
    id: uuid.UUID
    sender: str
    to: str | None
    subject: str
    received_at: datetime
    body: str
    status: str
    reason: str | None
    gate_method: str | None
    request: dict[str, Any] | None  # {"id", "status"}
    attachments: list[dict[str, Any]]  # {"id", "filename", "type", "size", "status"}
    decisions: list[DecisionRow]


class StepRow(TypedDict):
    id: str
    step: str
    status: str
    detail: dict[str, Any]
    started_at: datetime | None
    finished_at: datetime | None


class FieldRow(TypedDict):
    id: uuid.UUID
    name: str
    value: str | None
    normalised: Any
    confidence: float | None
    quote: str | None
    page: int | None
    corrected_value: str | None
    corrected_by: str | None
    corrected_at: datetime | None
    correction_note: str | None


class DocumentRow(TypedDict):
    doc_type: str
    pages: str  # "2" or "2–3"
    status: str
    fields: list[FieldRow]


class PageRow(TypedDict):
    number: int
    kind: str  # "image" | "text"
    doc_type: str | None
    confidence: float | None
    reason: str | None


class AttachmentFile(TypedDict):
    """What a download needs: the stored file and how to name and serve it."""

    filename: str
    content_type: str
    storage_path: str
    status: str


class FileRow(TypedDict):
    id: uuid.UUID
    filename: str
    content_type: str
    type: str
    status: str
    error: str | None
    pages: list[PageRow]
    documents: list[DocumentRow]


class FindingRow(TypedDict):
    id: str
    risk: str
    severity: str
    message: str
    source: str
    ref: str | None
    citation_kind: str | None
    citation_text: str | None


class CheckRow(TypedDict):
    name: str
    outcome: str
    detail: str | None


class ChatRow(TypedDict):
    role: str
    content: str
    citations: list[dict[str, str]]
    unverified: bool
    trace_url: str | None
    at: datetime


class CaseData(TypedDict):
    """Everything stored about a case; the page adds the approval verdict and renders the chat
    and the agent panel from it."""

    id: uuid.UUID
    email_id: uuid.UUID
    subject: str
    sender: str
    status: str
    category: str | None
    confidence: int | None
    confidence_level: str | None
    confidence_reasons: list[str]
    trace_url: str | None
    routing_reasons: list[str]
    agent_step: StepRow | None  # the latest `agent` step
    decisions: list[DecisionRow]
    chat: list[ChatRow]
    files: list[FileRow]
    findings: list[FindingRow]
    checks: list[CheckRow]
