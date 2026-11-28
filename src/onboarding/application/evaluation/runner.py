"""Runs one email through the real use cases in-process (P2): intake → gate → process_request,
with an inline dispatcher instead of the broker. Used by the eval and the replay tests."""

import shutil
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from onboarding.application import gate, intake
from onboarding.application.process_request import process_request
from onboarding.domain.enums import DocType
from onboarding.domain.interfaces.embedder import Embedder
from onboarding.domain.interfaces.llm import LLM
from onboarding.domain.rules.extraction.document_schema import DocumentSchema
from onboarding.infrastructure.database.models import OnboardingRequest
from onboarding.infrastructure.storage import LocalStorage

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


def run_email(
    eml: Path,
    *,
    work_dir: Path,
    session_factory: Callable[[], Session],
    llm: LLM,
    embedder: Embedder,
    schemas: dict[DocType, DocumentSchema],
    keywords: list[str],
    today: date = REFERENCE_DATE,
    max_workers: int = 1,
) -> CaseRun:
    inbox = work_dir / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    path = inbox / eml.name
    shutil.copy(eml, path)
    storage = LocalStorage(work_dir / "storage")
    dispatcher = InlineDispatcher()
    with session_factory() as session:
        result = intake.intake_file(
            path, session=session, storage=storage, dispatcher=dispatcher,
            processed_dir=work_dir / "processed", failed_dir=work_dir / "failed",
        )  # fmt: skip
        if result.outcome != "saved":
            return CaseRun(result.email_id, None)
        gate.process_email(
            result.email_id, session=session, storage=storage, llm=llm, dispatcher=dispatcher,
            keywords=keywords,
        )  # fmt: skip
        request_id = session.scalar(
            select(OnboardingRequest.id).where(OnboardingRequest.email_id == result.email_id)
        )
    if request_id is not None:
        process_request(
            request_id, session_factory=session_factory, storage=storage, llm=llm, schemas=schemas,
            max_workers=max_workers, today=today, embedder=embedder,
        )  # fmt: skip
    return CaseRun(result.email_id, request_id)
