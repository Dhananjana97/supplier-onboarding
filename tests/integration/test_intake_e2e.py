"""Phase 3 exit test against the running Compose stack (intake watcher, worker, app).

Each Phase 2 .eml is copied into data/inbox/ with a fresh Message-ID (so re-runs are not skipped
as duplicates); the test then waits for the expected email status, request and steps. Case 4 is
decided by the live LLM gate, so the test is skipped without an Anthropic key.

Run: docker compose up -d --build && uv run pytest -m integration tests/integration/test_intake_e2e.py
"""

import os
import time
import uuid
from pathlib import Path

import httpx
import pytest
import yaml
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from onboarding.domain.enums import EmailStatus, RequestStatus
from onboarding.infrastructure.config import Settings, get_settings
from onboarding.infrastructure.database.models import (
    Attachment,
    Email,
    OnboardingRequest,
    PipelineStep,
)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not Settings().anthropic_api_key, reason="needs ANTHROPIC_API_KEY"),
]

ROOT = Path(__file__).resolve().parents[2]
ANSWERS = yaml.safe_load((ROOT / "sample_data/answers.yaml").read_text())["cases"]
INBOX = ROOT / "data" / "inbox"
APP_URL = f"http://localhost:{os.environ.get('APP_PORT', '8010')}"
TIMEOUT = 90


def _drop(case_id: str, run: str) -> str:
    raw = (ROOT / "sample_data/emails" / f"{case_id}.eml").read_bytes()
    old = ANSWERS[case_id]["message_id"]
    new = old.replace("@", f".e2e-{run}@")
    INBOX.mkdir(parents=True, exist_ok=True)
    tmp = INBOX / f".{case_id}-{run}.tmp"  # not *.eml, so the watcher ignores it while writing
    tmp.write_bytes(raw.replace(old.encode(), new.encode(), 1))
    tmp.rename(INBOX / f"{case_id}-{run}.eml")
    return new


def _wait(session: Session, message_id: str, done) -> Email:
    deadline = time.time() + TIMEOUT
    while time.time() < deadline:
        session.expire_all()
        email = session.scalar(select(Email).where(Email.message_id == message_id))
        if email is not None and done(session, email):
            return email
        time.sleep(1)
    pytest.fail(f"{message_id} not finished within {TIMEOUT} s")


def _request(session: Session, email: Email) -> OnboardingRequest | None:
    return session.scalar(select(OnboardingRequest).where(OnboardingRequest.email_id == email.id))


def _finished(session: Session, email: Email) -> bool:
    if email.status is EmailStatus.ONBOARDING:
        request = _request(session, email)
        return request is not None and request.status is RequestStatus.PROCESSING
    return email.status is not EmailStatus.RECEIVED


def test_every_sample_email_lands_with_the_right_status():
    run = uuid.uuid4().hex[:8]
    ids = {case_id: _drop(case_id, run) for case_id in ANSWERS}
    engine = create_engine(get_settings().database_url)
    try:
        with Session(engine) as session:
            for case_id, message_id in ids.items():
                expected = ANSWERS[case_id]
                email = _wait(session, message_id, _finished)
                assert email.status.value == expected["email_status"], (
                    case_id,
                    email.status_reason,
                )
                assert email.status_reason

                steps = [
                    s.step
                    for s in session.scalars(
                        select(PipelineStep)
                        .where(PipelineStep.email_id == email.id)
                        .order_by(PipelineStep.started_at)
                    )
                ]
                if expected["email_status"] == "onboarding":
                    request = _request(session, email)
                    files = session.scalars(
                        select(Attachment.filename).where(Attachment.request_id == request.id)
                    ).all()
                    assert sorted(files) == sorted(f["file"] for f in expected["files"])
                    # Phase 4 processing continues after these (see test_extraction_e2e.py)
                    assert steps[:4] == [
                        "received", "gate", "request_created", "attachments_stored",
                    ]  # fmt: skip
                else:
                    assert _request(session, email) is None
                    assert steps == ["received", "gate"]
    finally:
        engine.dispose()
    assert not list(INBOX.glob(f"*-{run}.eml"))  # every file moved out of the inbox


def test_inbox_and_stream_show_a_new_email():
    run = uuid.uuid4().hex[:8]
    message_id = _drop("01-clean-it-services", run)
    engine = create_engine(get_settings().database_url)
    try:
        with Session(engine) as session:
            email = _wait(session, message_id, _finished)
    finally:
        engine.dispose()
    assert "Lumen Data Systems" in httpx.get(f"{APP_URL}/inbox/rows", timeout=10).text
    events = []
    with httpx.stream("GET", f"{APP_URL}/emails/{email.id}/stream", timeout=10) as r:
        for line in r.iter_lines():
            if line.startswith("event:"):
                events.append(line.split(":", 1)[1].strip())
            if "timeline" in events and "email" in events:
                break
    assert "timeline" in events and "email" in events
