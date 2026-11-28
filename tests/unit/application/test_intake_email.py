"""Intake use case on the in-memory unit of work (D-R6): saved, duplicate and unreadable files."""

from datetime import UTC, datetime

import pytest

from onboarding.application.use_cases.intake_email import intake_file
from onboarding.domain.entities import Email, PipelineStep
from onboarding.domain.enums import EmailStatus, StepStatus
from onboarding.domain.exceptions import EmlError
from onboarding.domain.rules.intake.email import ParsedEmail
from onboarding.domain.rules.intake.storage_keys import email_key
from tests.fakes import FakeDispatcher, InMemoryUnitOfWork, MemoryStorage


def _parsed(message_id="<m1@supplier.nl>") -> ParsedEmail:
    return ParsedEmail(
        message_id=message_id, from_address="anna@supplier.nl", from_name="Anna",
        to_address="onboarding@kestrel.nl", subject="Supplier registration",
        body_text="Please find our documents.", received_at=datetime(2026, 11, 28, tzinfo=UTC),
        attachments=[], skipped_inline=[],
    )  # fmt: skip


@pytest.fixture
def env(tmp_path):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    return {
        "uow": InMemoryUnitOfWork(), "storage": MemoryStorage(), "dispatcher": FakeDispatcher(),
        "inbox": inbox, "processed": tmp_path / "processed", "failed": tmp_path / "failed",
    }  # fmt: skip


def _intake(env, name: str, parse):
    path = env["inbox"] / name
    path.write_bytes(b"raw email bytes " + name.encode())
    return intake_file(
        path, uow=env["uow"], storage=env["storage"], dispatcher=env["dispatcher"],
        parse_email=parse, processed_dir=env["processed"], failed_dir=env["failed"],
    )  # fmt: skip


def test_a_readable_email_is_saved_then_sent_on(env):
    result = _intake(env, "a.eml", lambda raw: _parsed())
    assert result.outcome == "saved" and result.moved_to.parent == env["processed"]
    [email] = env["uow"].stored(Email)
    assert email.id == result.email_id and email.status is EmailStatus.RECEIVED
    assert env["storage"].read(email_key(email.id)).startswith(b"raw email bytes")
    [step] = env["uow"].stored(PipelineStep)
    assert (step.step, step.status) == ("received", StepStatus.DONE)
    assert env["dispatcher"].emails == [email.id]  # sent after the commit (T44)


def test_the_same_message_id_twice_is_taken_in_once(env):
    first = _intake(env, "a.eml", lambda raw: _parsed())
    second = _intake(env, "b.eml", lambda raw: _parsed())
    assert second.outcome == "duplicate" and second.email_id == first.email_id
    assert len(env["uow"].stored(Email)) == 1 and env["dispatcher"].emails == [first.email_id]


def test_an_unreadable_file_gets_a_failed_row_and_goes_to_failed(env):
    def broken(raw):
        raise EmlError("not an email")

    result = _intake(env, "junk.eml", broken)
    assert result.outcome == "failed" and result.moved_to.parent == env["failed"]
    [email] = env["uow"].stored(Email)
    assert email.status is EmailStatus.FAILED and "not an email" in email.status_reason
    assert email.message_id.startswith("sha256:")  # fallback id from the bytes
    assert env["uow"].stored(PipelineStep)[0].status is StepStatus.FAILED
    assert env["dispatcher"].emails == []
