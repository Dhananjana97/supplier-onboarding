"""Gmail intake end to end up to the database: fake mailbox → poller → watcher → intake (D-G5)."""

import uuid
from pathlib import Path

import pytest
import yaml
from sqlalchemy import select

from onboarding.application.use_cases.intake_email import intake_file
from onboarding.domain.enums import EmailStatus
from onboarding.infrastructure.database.models import Email
from onboarding.infrastructure.eml_reader import parse_eml
from onboarding.infrastructure.storage import LocalStorage
from onboarding.presentation.intake.gmail_poller import poll_once
from onboarding.presentation.intake.watcher import StableFiles
from tests.fakes.mailbox import FakeMailbox
from tests.integration.conftest import SharedSessionUnitOfWork

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "sample_data"
ANSWERS = yaml.safe_load((SAMPLES / "answers.yaml").read_text())["cases"]


class FakeDispatcher:
    def __init__(self):
        self.emails: list[uuid.UUID] = []

    def process_email(self, email_id):
        self.emails.append(email_id)

    def process_request(self, request_id):
        pass


def _take_in(folders, session, dispatcher):
    stable = StableFiles()
    stable.ready(folders["inbox"])
    return [
        intake_file(
            path,
            uow=SharedSessionUnitOfWork(session),
            storage=LocalStorage(folders["files"]),
            dispatcher=dispatcher,
            parse_email=parse_eml,
            processed_dir=folders["processed"],
            failed_dir=folders["failed"],
        )
        for path in stable.ready(folders["inbox"])
    ]


@pytest.fixture
def folders(tmp_path):
    out = {n: tmp_path / n for n in ("inbox", "processed", "failed", "files")}
    for f in out.values():
        f.mkdir()
    return out


def test_gmail_email_is_saved_and_sent_on(folders, db_session):
    raw = (SAMPLES / "emails" / "01-clean-it-services.eml").read_bytes()
    box = FakeMailbox({"41": raw})
    dispatcher = FakeDispatcher()

    poll_once(box, folders["inbox"])
    [result] = _take_in(folders, db_session, dispatcher)

    assert result.outcome == "saved"
    email = db_session.scalar(select(Email).where(Email.id == result.email_id))
    assert email.message_id == ANSWERS["01-clean-it-services"]["message_id"]
    assert email.status == EmailStatus.RECEIVED
    assert dispatcher.emails == [email.id]
    assert box.seen == {"41"}
    assert (folders["processed"] / "gmail-7-41.eml").exists()


def test_same_gmail_email_twice_is_taken_in_once(folders, db_session):
    """Marking read failed, so the next poll hands the message off again (P2 → R5)."""
    raw = (SAMPLES / "emails" / "02-messy-cleaning-contractor.eml").read_bytes()
    box = FakeMailbox({"42": raw})
    box.fail_mark.add("42")
    dispatcher = FakeDispatcher()

    poll_once(box, folders["inbox"])
    first = _take_in(folders, db_session, dispatcher)
    poll_once(box, folders["inbox"])
    second = _take_in(folders, db_session, dispatcher)

    assert [r.outcome for r in first + second] == ["saved", "duplicate"]
    assert len(dispatcher.emails) == 1


def test_unreadable_gmail_message_still_gets_a_failed_row(folders, db_session):
    box = FakeMailbox({"43": b"\x00\x01 not an email"})
    poll_once(box, folders["inbox"])
    [result] = _take_in(folders, db_session, FakeDispatcher())
    assert result.outcome == "failed"
    assert box.seen == {"43"}  # handed off; intake keeps the failed row (T67)
