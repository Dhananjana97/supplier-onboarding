"""Runs one email through the real use cases in-process (P2): intake → gate → process_request,
with an inline dispatcher instead of the broker. Used by the eval and the replay tests."""

import shutil
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from onboarding.application.queries.interfaces import KnowledgeSearch
from onboarding.application.use_cases import gate_email, intake_email
from onboarding.application.use_cases.process_request import process_request
from onboarding.domain.enums import DocType
from onboarding.domain.interfaces.embedder import Embedder
from onboarding.domain.interfaces.llm import LLM
from onboarding.domain.interfaces.readers import DocumentReader, EmlParser
from onboarding.domain.interfaces.storage import FileStorage
from onboarding.domain.interfaces.unit_of_work import UnitOfWork
from onboarding.domain.rules.extraction.document_schema import DocumentSchema
from onboarding.domain.rules.verification.checks.base import PolicyRules
from onboarding.domain.rules.verification.confidence import ConfidenceRules

REFERENCE_DATE = date(2026, 11, 28)  # pinned "today" so checks and prompts are reproducible


@dataclass
class InlineDispatcher:
    emails: list[uuid.UUID] = field(default_factory=list)
    requests: list[uuid.UUID] = field(default_factory=list)

    def process_email(self, email_id):
        self.emails.append(email_id)

    def process_request(self, request_id):
        self.requests.append(request_id)


@dataclass(frozen=True)
class CaseRun:
    email_id: uuid.UUID | None
    request_id: uuid.UUID | None


@dataclass(frozen=True)
class PipelineDeps:
    """Everything the pipeline is given from outside, built by the caller."""

    uow_factory: Callable[[], UnitOfWork]
    llm: LLM
    embedder: Embedder
    search: KnowledgeSearch
    schemas: dict[DocType, DocumentSchema]
    keywords: list[str]
    read_file: DocumentReader
    parse_email: EmlParser
    rules: PolicyRules
    confidence_rules: ConfidenceRules


def run_email(
    eml: Path,
    *,
    work_dir: Path,
    deps: PipelineDeps,
    storage_for: Callable[[Path], FileStorage],
    today: date = REFERENCE_DATE,
    max_workers: int = 1,
) -> CaseRun:
    inbox = work_dir / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    path = inbox / eml.name
    shutil.copy(eml, path)
    storage = storage_for(work_dir / "storage")
    dispatcher = InlineDispatcher()
    result = intake_email.intake_file(
        path, uow=deps.uow_factory(), storage=storage, dispatcher=dispatcher,
        parse_email=deps.parse_email, processed_dir=work_dir / "processed",
        failed_dir=work_dir / "failed",
    )  # fmt: skip
    if result.outcome != "saved":
        return CaseRun(result.email_id, None)
    gate_email.process_email(
        result.email_id, uow=deps.uow_factory(), storage=storage, llm=deps.llm,
        dispatcher=dispatcher, keywords=deps.keywords, parse_email=deps.parse_email,
    )  # fmt: skip
    with deps.uow_factory() as uow:
        request_id = uow.requests.id_by_email(result.email_id)
    if request_id is not None:
        process_request(
            request_id, uow_factory=deps.uow_factory, storage=storage, llm=deps.llm,
            schemas=deps.schemas, read_file=deps.read_file, rules=deps.rules,
            confidence_rules=deps.confidence_rules, embedder=deps.embedder, search=deps.search,
            max_workers=max_workers, today=today,
        )  # fmt: skip
    return CaseRun(result.email_id, request_id)
