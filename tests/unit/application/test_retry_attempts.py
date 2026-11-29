"""Worker retries (T121): before the final attempt a failure leaves the email / request so the
retry runs again; the final attempt marks it FAILED. Either way the error is re-raised."""

import uuid
from datetime import UTC, datetime

import pytest

from onboarding.application.use_cases import gate_email
from onboarding.application.use_cases import process_request as process_request_module
from onboarding.domain import entities as e
from onboarding.domain.enums import EmailStatus, RequestStatus, StepStatus
from onboarding.domain.exceptions import LLMError
from onboarding.domain.rules.intake.email import ParsedEmail
from tests.fakes import FakeDispatcher, FakeLLM, InMemoryUnitOfWork, MemoryStorage


def _parsed(_: bytes) -> ParsedEmail:
    return ParsedEmail(
        message_id="<m1@example.nl>", from_address="anna@example.nl", from_name="Anna",
        to_address="onboarding@kestrel.nl", subject="Registration", body_text="Documents",
        received_at=datetime(2026, 11, 29, tzinfo=UTC), attachments=[], skipped_inline=[],
    )  # fmt: skip


def _gate(uow: InMemoryUnitOfWork, *, final_attempt: bool) -> uuid.UUID:
    storage = MemoryStorage()
    storage.save("emails/x.eml", b"raw")
    email = e.Email(message_id="<m1@example.nl>", from_address="a@b.nl", raw_path="emails/x.eml")
    with uow:
        uow.emails.add(email)
        uow.commit()
    llm = FakeLLM().queue("gate", LLMError("provider overloaded"))
    with pytest.raises(LLMError, match="overloaded"):
        gate_email.process_email(
            email.id, uow=uow, storage=storage, llm=llm, dispatcher=FakeDispatcher(),
            keywords=["registration"], parse_email=_parsed, final_attempt=final_attempt,
        )  # fmt: skip
    return email.id


def test_gate_failure_before_the_final_attempt_keeps_the_email_received():
    uow = InMemoryUnitOfWork()
    email_id = _gate(uow, final_attempt=False)
    email = next(m for m in uow.stored(e.Email) if m.id == email_id)
    assert email.status is EmailStatus.RECEIVED  # the retry gates it again
    assert [s.status for s in uow.stored(e.PipelineStep)] == [StepStatus.FAILED]


def test_gate_failure_on_the_final_attempt_marks_the_email_failed():
    uow = InMemoryUnitOfWork()
    email_id = _gate(uow, final_attempt=True)
    email = next(m for m in uow.stored(e.Email) if m.id == email_id)
    assert email.status is EmailStatus.FAILED and "overloaded" in email.status_reason


def _run_failing_request(monkeypatch, *, final_attempt: bool) -> RequestStatus:
    uow = InMemoryUnitOfWork()
    email = e.Email(message_id="<r@test>", from_address="a@b.nl", raw_path="emails/r")
    request = e.OnboardingRequest(email_id=email.id, status=RequestStatus.PENDING)
    with uow:
        uow.emails.add(email)
        uow.requests.add(request)
        uow.commit()

    def boom(*_, **__):
        raise RuntimeError("checks crashed")

    monkeypatch.setattr(process_request_module, "_run_stages", boom)
    with pytest.raises(RuntimeError, match="checks crashed"):
        process_request_module.process_request(
            request.id, uow_factory=lambda: uow, storage=MemoryStorage(), llm=FakeLLM(),
            schemas={}, read_file=None, rules=None, confidence_rules=None, embedder=None,
            search=None, final_attempt=final_attempt,
        )  # fmt: skip
    return next(r for r in uow.stored(e.OnboardingRequest) if r.id == request.id).status


def test_request_failure_before_the_final_attempt_releases_the_claim(monkeypatch):
    assert _run_failing_request(monkeypatch, final_attempt=False) is RequestStatus.PENDING


def test_request_failure_on_the_final_attempt_marks_the_request_failed(monkeypatch):
    assert _run_failing_request(monkeypatch, final_attempt=True) is RequestStatus.FAILED
