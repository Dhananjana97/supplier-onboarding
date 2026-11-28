"""In-memory repositories (D-R6): the same contracts as the SQL ones in
infrastructure/database/repositories, over plain dicts.

Like the database, they hand out copies: changing an entity changes nothing stored until
`update()` is called, and a test sees only what a use case saved. Lists come back in creation
order, as the SQL repositories return them.
"""

import copy
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field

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
from onboarding.domain.enums import AttachmentStatus, DocumentStatus, KbKind, RequestStatus
from onboarding.domain.exceptions import DuplicateEmail


@dataclass
class Tables:
    """Everything stored, one dict per entity type, keyed by id (KbSource by kind)."""

    rows: dict[type, dict] = field(default_factory=dict)

    def table(self, entity_type: type) -> dict:
        return self.rows.setdefault(entity_type, {})


def _copy(entity):
    return copy.deepcopy(entity)


class _Repo:
    def __init__(self, tables: Tables) -> None:
        self.t = tables

    def _get(self, entity_type, key):
        row = self.t.table(entity_type).get(key)
        return None if row is None else _copy(row)

    def _add(self, entity, key=None):
        self.t.table(type(entity))[entity.id if key is None else key] = _copy(entity)

    def _update(self, entity, key=None):
        table = self.t.table(type(entity))
        key = entity.id if key is None else key
        if key not in table:
            raise LookupError(f"{type(entity).__name__} {key} is not stored")
        table[key] = _copy(entity)

    def _all(self, entity_type, keep=lambda e: True, key=lambda e: e.created_at):
        return [_copy(e) for e in sorted(self.t.table(entity_type).values(), key=key) if keep(e)]


class MemoryEmailRepository(_Repo):
    def get(self, email_id):
        return self._get(Email, email_id)

    def id_by_message_id(self, message_id):
        return next((e.id for e in self._all(Email) if e.message_id == message_id), None)

    def add(self, email):
        if self.id_by_message_id(email.message_id) is not None:
            raise DuplicateEmail(email.message_id)
        self._add(email)

    def update(self, email):
        self._update(email)


class MemoryRequestRepository(_Repo):
    def get(self, request_id):
        return self._get(OnboardingRequest, request_id)

    def id_by_email(self, email_id):
        return next((r.id for r in self._all(OnboardingRequest) if r.email_id == email_id), None)

    def add(self, request):
        self._add(request)

    def update(self, request):
        self._update(request)

    def claim(self, request_id):
        row = self.t.table(OnboardingRequest).get(request_id)
        if row is None or row.status is not RequestStatus.PENDING:
            return False
        row.status = RequestStatus.PROCESSING
        return True

    def attachments(self, request_id, *, statuses: Iterable[AttachmentStatus] | None = None):
        wanted = None if statuses is None else set(statuses)
        return self._all(
            Attachment,
            lambda a: a.request_id == request_id and (wanted is None or a.status in wanted),
        )

    def get_attachment(self, attachment_id):
        return self._get(Attachment, attachment_id)

    def add_attachment(self, attachment):
        self._add(attachment)

    def update_attachment(self, attachment):
        self._update(attachment)


class MemoryDocumentRepository(_Repo):
    def pages(self, attachment_id):
        return self._all(Page, lambda p: p.attachment_id == attachment_id, lambda p: p.page_number)

    def add_page(self, page):
        self._add(page)

    def update_page(self, page):
        self._update(page)

    def documents(self, request_id, *, statuses: Iterable[DocumentStatus] | None = None):
        wanted = None if statuses is None else set(statuses)
        return self._all(
            Document,
            lambda d: d.request_id == request_id and (wanted is None or d.status in wanted),
            lambda d: (d.created_at, d.first_page),
        )

    def get_document(self, document_id):
        return self._get(Document, document_id)

    def add_document(self, document):
        self._add(document)

    def update_document(self, document):
        self._update(document)

    def fields(self, document_id):
        return self._all(ExtractedField, lambda f: f.document_id == document_id)

    def get_field(self, field_id):
        return self._get(ExtractedField, field_id)

    def add_field(self, field):
        self._add(field)

    def update_field(self, field):
        self._update(field)


class MemoryVerificationRepository(_Repo):
    def checks(self, request_id):
        return self._all(CheckResult, lambda c: c.request_id == request_id)

    def add_check(self, check):
        self._add(check)

    def findings(self, request_id):
        return self._all(Finding, lambda f: f.request_id == request_id)

    def add_finding(self, finding):
        self._add(finding)


class MemoryDecisionRepository(_Repo):
    def for_request(self, request_id):
        return self._all(Decision, lambda d: d.request_id == request_id)

    def add(self, decision):
        self._add(decision)


class MemorySupplierRepository(_Repo):
    def get(self, supplier_id):
        return self._get(Supplier, supplier_id)

    def all(self):
        return self._all(Supplier, key=lambda s: (s.name, str(s.id)))

    def count(self):
        return len(self.t.table(Supplier))

    def add(self, supplier):
        self._add(supplier)

    def update(self, supplier):
        self._update(supplier)


class MemoryKnowledgeBaseRepository(_Repo):
    def source(self, kind: KbKind):
        return self._get(KbSource, kind)

    def save_source(self, source):
        self.t.table(KbSource)[source.kind] = _copy(source)

    def replace_chunks(self, kind, chunks):
        table = self.t.table(KbChunk)
        for key in [k for k, c in table.items() if c.kind is kind]:
            del table[key]
        for chunk in chunks:
            self._add(chunk)

    def chunks(self, kind):
        out = self._all(KbChunk, lambda c: c.kind is kind, lambda c: (c.created_at, c.ref))
        for c in out:
            c.embedding = None  # read without the vector, like the SQL repository
        return out

    def chunk(self, kind, ref):
        found = next((c for c in self.chunks(kind) if c.ref == ref), None)
        return found

    def add_chunk(self, chunk):
        self._add(chunk)

    def update_chunk(self, chunk):
        if chunk.embedding is None:
            raise ValueError("update_chunk needs the embedding")
        self._update(chunk)


class MemoryStepRepository(_Repo):
    def get(self, step_id: uuid.UUID):
        return self._get(PipelineStep, step_id)

    def for_email(self, email_id):
        return self._all(
            PipelineStep, lambda s: s.email_id == email_id, lambda s: (s.started_at, s.created_at)
        )

    def add(self, step):
        self._add(step)

    def update(self, step):
        self._update(step)


class MemoryChatRepository(_Repo):
    def get(self, message_id):
        return self._get(ChatMessage, message_id)

    def for_request(self, request_id):
        return self._all(ChatMessage, lambda m: m.request_id == request_id)

    def add(self, message):
        self._add(message)
