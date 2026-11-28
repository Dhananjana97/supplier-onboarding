"""process_request: claim → every attachment read, classified, grouped and extracted, files in
parallel threads (D-P4j) → assembly (D-P4k) → deterministic checks (Phase 5) → verification
(Phase 6). A file that fails
counts as done (T45). Then checks, verification and routing set the request's queue."""

import contextvars
import logging
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from onboarding.application.classify import classify_pages
from onboarding.application.extract import MAX_PAGES, extract_document
from onboarding.application.reading import read_attachment
from onboarding.application.requests import claim_request
from onboarding.application.run_checks import run_checks
from onboarding.application.steps import step
from onboarding.application.verify_request import verify_request
from onboarding.domain.enums import (
    AttachmentStatus,
    CitationKind,
    DocType,
    DocumentStatus,
    FindingSource,
)
from onboarding.domain.interfaces.embedder import Embedder
from onboarding.domain.interfaces.llm import LLM
from onboarding.domain.interfaces.storage import FileStorage
from onboarding.domain.rules.extraction.assembly import DocInfo, FileInfo, assemble
from onboarding.domain.rules.extraction.document_schema import DocumentSchema
from onboarding.domain.rules.verification.checks.base import PolicyRules
from onboarding.domain.rules.verification.confidence import ConfidenceRules
from onboarding.infrastructure.database.models import (
    Attachment,
    Document,
    ExtractedField,
    Finding,
    OnboardingRequest,
)
from onboarding.infrastructure.kb_sources import get_confidence_rules, get_policy_rules
from onboarding.infrastructure.llm.embeddings import get_embedder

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
        detail["note"] = "Checks, verification and routing follow"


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
    embedder: Embedder | None = None,
    confidence_rules: ConfidenceRules | None = None,
) -> bool:
    """Returns False when the request was already claimed (a repeated message).
    After assembly: checks (Phase 5), then verification, confidence and routing (Phase 6).
    The whole run is one LangSmith trace whose URL is saved on the request (D-P6j)."""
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

    with _trace(request_id) as trace_url:
        if trace_url:
            with session_factory() as session:
                session.get(OnboardingRequest, request_id).langsmith_trace_url = trace_url
                session.commit()

        def work(attachment_id: uuid.UUID) -> None:
            _process_file(
                attachment_id, email_id, session_factory=session_factory, storage=storage,
                llm=llm, schemas=schemas,
            )  # fmt: skip

        if max_workers > 1:
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                # copy the trace context into each thread so its calls nest under the root
                futures = [
                    pool.submit(contextvars.copy_context().run, work, a) for a in attachment_ids
                ]
                for f in futures:
                    f.result()
        else:
            for attachment_id in attachment_ids:
                work(attachment_id)

        with session_factory() as session:
            _assemble(session, session.get(OnboardingRequest, request_id), schemas)
        with session_factory() as session:
            run_checks(session, request_id, rules or get_policy_rules(), today)
        with session_factory() as session:
            verify_request(
                session, request_id, llm=llm, embedder=embedder or get_embedder(),
                confidence_rules=confidence_rules or get_confidence_rules(), schemas=schemas,
            )  # fmt: skip
    return True


@contextmanager
def _trace(request_id: uuid.UUID):
    """One root LangSmith run for the whole request when tracing is on; yields its URL."""
    from langsmith import trace
    from langsmith.utils import tracing_is_enabled

    if not tracing_is_enabled():
        yield None
        return
    with trace("process_request", run_type="chain", inputs={"request_id": str(request_id)}) as run:
        try:
            url = run.get_url()
        except Exception:  # noqa: BLE001 - a missing link must not stop processing
            url = None
        yield url
