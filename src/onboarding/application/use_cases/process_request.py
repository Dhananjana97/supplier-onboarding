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

from onboarding.application.queries.interfaces import KnowledgeSearch
from onboarding.application.steps import step
from onboarding.application.use_cases.create_request import claim_request
from onboarding.application.use_cases.stages.classify_pages import classify_pages
from onboarding.application.use_cases.stages.extract_documents import MAX_PAGES, extract_document
from onboarding.application.use_cases.stages.read_files import read_attachment
from onboarding.application.use_cases.stages.run_checks import run_checks
from onboarding.application.use_cases.stages.verify_request import verify_request
from onboarding.domain.entities import Finding, OnboardingRequest
from onboarding.domain.enums import (
    AttachmentStatus,
    CitationKind,
    DocType,
    DocumentStatus,
    FindingSource,
    RequestStatus,
)
from onboarding.domain.interfaces.embedder import Embedder
from onboarding.domain.interfaces.llm import LLM
from onboarding.domain.interfaces.readers import DocumentReader
from onboarding.domain.interfaces.storage import FileStorage
from onboarding.domain.interfaces.unit_of_work import UnitOfWork
from onboarding.domain.rules.extraction.assembly import DocInfo, FileInfo, assemble
from onboarding.domain.rules.extraction.document_schema import DocumentSchema
from onboarding.domain.rules.verification.checks.base import PolicyRules
from onboarding.domain.rules.verification.confidence import ConfidenceRules

log = logging.getLogger(__name__)
UowFactory = Callable[[], UnitOfWork]


def _process_file(
    attachment_id: uuid.UUID,
    email_id: uuid.UUID,
    *,
    uow: UnitOfWork,
    storage: FileStorage,
    llm: LLM,
    schemas: dict[DocType, DocumentSchema],
    read_file: DocumentReader,
) -> None:
    with uow:
        try:
            pages = read_attachment(uow, attachment_id, email_id, storage, read_file)
            if not pages:
                uow.commit()
                return
            documents = classify_pages(uow, attachment_id, email_id, pages, llm, storage)
            for document in documents:
                if document.status is DocumentStatus.PENDING:
                    extract_document(
                        uow, document.id, email_id, pages, schemas[document.doc_type], llm,
                        storage,
                    )  # fmt: skip
            attachment = uow.requests.get_attachment(attachment_id)
            attachment.status = AttachmentStatus.EXTRACTED
            uow.requests.update_attachment(attachment)
            uow.commit()
        except Exception as e:  # T45: a failed file counts as done
            log.exception("file %s failed", attachment_id)
            uow.rollback()
            attachment = uow.requests.get_attachment(attachment_id)
            attachment.status = AttachmentStatus.FAILED
            attachment.error = f"{type(e).__name__}: {e}"
            uow.requests.update_attachment(attachment)
            uow.commit()


def _assemble(uow: UnitOfWork, request: OnboardingRequest, schemas) -> None:
    attachments = uow.requests.attachments(request.id)
    names = {a.id: a.filename for a in attachments}
    docs = uow.documents.documents(request.id)
    doc_infos = []
    for d in docs:
        fields = {f.name: f for f in uow.documents.fields(d.id)}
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
        uow, email_id=request.email_id, request_id=request.id, name="assemble_request"
    ) as detail:
        result = assemble([FileInfo(a.filename, a.status, a.error) for a in attachments], doc_infos)
        for f in result.findings:
            uow.verification.add_finding(Finding(
                request_id=request.id, source=FindingSource.ASSEMBLY,
                risk_category=f.risk_category, severity=f.severity, message=f.message,
                citation_kind=CitationKind.DOCUMENT if f.citation_ref else None,
                citation_ref=f.citation_ref,
            ))  # fmt: skip
        request = uow.requests.get(request.id)
        request.supplier_category = result.supplier_category
        uow.requests.update(request)
        detail["slots"] = {k: v for k, v in result.slots.items() if v}
        detail["supplier_category"] = (
            result.supplier_category.value if result.supplier_category else None
        )
        detail["findings"] = [f.message for f in result.findings]
        detail["note"] = "Checks, verification and routing follow"


def process_request(
    request_id: uuid.UUID,
    *,
    uow_factory: UowFactory,
    storage: FileStorage,
    llm: LLM,
    schemas: dict[DocType, DocumentSchema],
    read_file: DocumentReader,
    rules: PolicyRules,
    confidence_rules: ConfidenceRules,
    embedder: Embedder,
    search: KnowledgeSearch,
    max_workers: int = 4,
    today: date | None = None,
    final_attempt: bool = True,
) -> bool:
    """Returns False when the request was already claimed (a repeated message).
    After assembly: checks (Phase 5), then verification, confidence and routing (Phase 6).
    The whole run is one LangSmith trace whose URL is saved on the request (D-P6j).
    Each file runs in its own thread with its own unit of work from `uow_factory`.
    If a stage raises, the error is re-raised so the worker can retry (T121): before the final
    attempt the claim is released (back to pending) so the retry runs again; the final attempt
    marks the request FAILED."""
    with uow_factory() as uow:
        if not claim_request(uow, request_id):
            return False
        email_id = uow.requests.get(request_id).email_id
        attachment_ids = [a.id for a in uow.requests.attachments(request_id)]

    try:
        _run_stages(
            request_id, email_id, attachment_ids, uow_factory=uow_factory, storage=storage,
            llm=llm, schemas=schemas, read_file=read_file, rules=rules,
            confidence_rules=confidence_rules, embedder=embedder, search=search,
            max_workers=max_workers, today=today,
        )  # fmt: skip
    except Exception:
        log.exception("request %s failed (final attempt: %s)", request_id, final_attempt)
        with uow_factory() as uow:
            request = uow.requests.get(request_id)
            request.status = RequestStatus.FAILED if final_attempt else RequestStatus.PENDING
            uow.requests.update(request)
            uow.commit()
        raise
    return True


def _run_stages(
    request_id: uuid.UUID,
    email_id: uuid.UUID,
    attachment_ids: list[uuid.UUID],
    *,
    uow_factory: UowFactory,
    storage: FileStorage,
    llm: LLM,
    schemas: dict[DocType, DocumentSchema],
    read_file: DocumentReader,
    rules: PolicyRules,
    confidence_rules: ConfidenceRules,
    embedder: Embedder,
    search: KnowledgeSearch,
    max_workers: int,
    today: date | None,
) -> None:
    with _trace(request_id) as trace_url:
        if trace_url:
            with uow_factory() as uow:
                request = uow.requests.get(request_id)
                request.langsmith_trace_url = trace_url
                uow.requests.update(request)
                uow.commit()

        def work(attachment_id: uuid.UUID) -> None:
            _process_file(
                attachment_id, email_id, uow=uow_factory(), storage=storage, llm=llm,
                schemas=schemas, read_file=read_file,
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

        with uow_factory() as uow:
            _assemble(uow, uow.requests.get(request_id), schemas)
        with uow_factory() as uow:
            run_checks(uow, request_id, rules, today)
        with uow_factory() as uow:
            verify_request(
                uow, request_id, llm=llm, embedder=embedder, search=search,
                confidence_rules=confidence_rules, schemas=schemas,
            )  # fmt: skip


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
