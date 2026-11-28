"""process_request: claim → every attachment read, classified, grouped and extracted, files in
parallel threads (D-P4j) → assembly (D-P4k) → deterministic checks (Phase 5). A file that fails
counts as done (T45). The request stays *processing* until Phase 6 routes it (D-P4l)."""

import logging
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from onboarding.application.classify import classify_pages
from onboarding.application.extract import MAX_PAGES, extract_document
from onboarding.application.reading import read_attachment
from onboarding.application.requests import claim_request
from onboarding.application.run_checks import run_checks
from onboarding.application.steps import step
from onboarding.domain.assembly import DocInfo, FileInfo, assemble
from onboarding.domain.checks.base import PolicyRules
from onboarding.domain.document_schema import DocumentSchema
from onboarding.domain.enums import (
    AttachmentStatus,
    CitationKind,
    DocType,
    DocumentStatus,
    FindingSource,
)
from onboarding.infrastructure.kb_sources import get_policy_rules
from onboarding.infrastructure.llm.client import LLM
from onboarding.infrastructure.models import (
    Attachment,
    Document,
    ExtractedField,
    Finding,
    OnboardingRequest,
)
from onboarding.infrastructure.storage import FileStorage

log = logging.getLogger(__name__)
SessionFactory = Callable[[], Session]


def _process_file(
    attachment_id: uuid.UUID,
    email_id: uuid.UUID,
    *,
    session_factory: SessionFactory,
    storage: FileStorage,
    llm: LLM,
    schemas: dict[DocType, DocumentSchema],
) -> None:
    with session_factory() as session:
        try:
            pages = read_attachment(session, attachment_id, email_id, storage)
            if not pages:
                session.commit()
                return
            documents = classify_pages(session, attachment_id, email_id, pages, llm, storage)
            for document in documents:
                if document.status is DocumentStatus.PENDING:
                    extract_document(
                        session, document.id, email_id, pages, schemas[document.doc_type], llm,
                        storage,
                    )  # fmt: skip
            attachment = session.get(Attachment, attachment_id)
            attachment.status = AttachmentStatus.EXTRACTED
            session.commit()
        except Exception as e:  # T45: a failed file counts as done
            log.exception("file %s failed", attachment_id)
            session.rollback()
            attachment = session.get(Attachment, attachment_id)
            attachment.status = AttachmentStatus.FAILED
            attachment.error = f"{type(e).__name__}: {e}"
            session.commit()


def _assemble(session: Session, request: OnboardingRequest, schemas) -> None:
    attachments = session.scalars(
        select(Attachment)
        .where(Attachment.request_id == request.id)
        .order_by(Attachment.created_at)
    ).all()
    names = {a.id: a.filename for a in attachments}
    docs = session.scalars(
        select(Document)
        .where(Document.request_id == request.id)
        .order_by(Document.created_at, Document.first_page)
    ).all()
    doc_infos = []
    for d in docs:
        fields = {
            f.name: f
            for f in session.scalars(
                select(ExtractedField).where(ExtractedField.document_id == d.id)
            )
        }
        missing = []
        category = None
        if d.status is DocumentStatus.EXTRACTED:
            missing = [
                s.name
                for s in schemas[d.doc_type].required_fields
                if fields.get(s.name) is None or fields[s.name].value is None
            ]
            if d.doc_type is DocType.REGISTRATION_FORM and "supplier_category" in fields:
                category = fields["supplier_category"].normalised_value
        doc_infos.append(DocInfo(
            filename=names[d.attachment_id], doc_type=d.doc_type, status=d.status,
            first_page=d.first_page, last_page=d.last_page, missing_required=missing,
            category=category, pages_over_cap=max(0, d.last_page - d.first_page + 1 - MAX_PAGES),
        ))  # fmt: skip

    with step(
        session, email_id=request.email_id, request_id=request.id, name="assemble_request"
    ) as detail:
        result = assemble([FileInfo(a.filename, a.status, a.error) for a in attachments], doc_infos)
        for f in result.findings:
            session.add(Finding(
                request_id=request.id, source=FindingSource.ASSEMBLY,
                risk_category=f.risk_category, severity=f.severity, message=f.message,
                citation_kind=CitationKind.DOCUMENT if f.citation_ref else None,
                citation_ref=f.citation_ref,
            ))  # fmt: skip
        request = session.get(OnboardingRequest, request.id)
        request.supplier_category = result.supplier_category
        detail["slots"] = {k: v for k, v in result.slots.items() if v}
        detail["supplier_category"] = (
            result.supplier_category.value if result.supplier_category else None
        )
        detail["findings"] = [f.message for f in result.findings]
        detail["note"] = "Checks follow; agent and routing come in Phase 6"


def process_request(
    request_id: uuid.UUID,
    *,
    session_factory: SessionFactory,
    storage: FileStorage,
    llm: LLM,
    schemas: dict[DocType, DocumentSchema],
    max_workers: int = 4,
    rules: PolicyRules | None = None,
    today: date | None = None,
) -> bool:
    """Returns False when the request was already claimed (a repeated message).
    After assembly the deterministic checks run (Phase 5); `today` is fixed by tests."""
    with session_factory() as session:
        if not claim_request(session, request_id):
            return False
        request = session.get(OnboardingRequest, request_id)
        email_id = request.email_id
        attachment_ids = session.scalars(
            select(Attachment.id)
            .where(Attachment.request_id == request_id)
            .order_by(Attachment.created_at)
        ).all()

    def work(attachment_id: uuid.UUID) -> None:
        _process_file(
            attachment_id, email_id, session_factory=session_factory, storage=storage, llm=llm,
            schemas=schemas,
        )  # fmt: skip

    if max_workers > 1:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            list(pool.map(work, attachment_ids))
    else:
        for attachment_id in attachment_ids:
            work(attachment_id)

    with session_factory() as session:
        _assemble(session, session.get(OnboardingRequest, request_id), schemas)
    with session_factory() as session:
        run_checks(session, request_id, rules or get_policy_rules(), today)
    return True
