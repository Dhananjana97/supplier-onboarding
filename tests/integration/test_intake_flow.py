"""Phase 3 use cases against real Postgres (fake LLM and dispatcher, temp folders)."""

import shutil
import uuid
from pathlib import Path

import pytest
import yaml
from sqlalchemy import select

from onboarding.application.use_cases import create_request as requests
from onboarding.application.use_cases import decide_flagged_email as flagged
from onboarding.application.use_cases import gate_email as gate
from onboarding.application.use_cases import intake_email as intake
from onboarding.domain.enums import (
    DecisionAction,
    EmailStatus,
    GateMethod,
    RequestStatus,
)
from onboarding.domain.rules.intake.gate import GateAnswer, LlmGateDecision
from onboarding.infrastructure.database.models import (
    Attachment,
    Decision,
    Email,
    OnboardingRequest,
    PipelineStep,
)
from onboarding.infrastructure.eml_reader import parse_eml
from onboarding.infrastructure.gate_config import load_keywords
from onboarding.infrastructure.storage import LocalStorage
from tests.fakes import FakeDispatcher, FakeLLM
from tests.integration.conftest import SharedSessionUnitOfWork

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "sample_data"
ANSWERS = yaml.safe_load((SAMPLES / "answers.yaml").read_text())["cases"]
KEYWORDS = load_keywords(ROOT / "config" / "gate.yaml")


@pytest.fixture
def env(tmp_path, db_session):
    folders = {n: tmp_path / n for n in ("inbox", "processed", "failed", "files")}
    for f in folders.values():
        f.mkdir()
    return {
        "session": db_session,
        "uow": SharedSessionUnitOfWork(db_session),
        "storage": LocalStorage(folders["files"]),
        "dispatcher": FakeDispatcher(),
        "llm": FakeLLM(),
        **folders,
    }


def _drop(env, case_id: str) -> Path:
    path = env["inbox"] / f"{case_id}.eml"
    shutil.copy(SAMPLES / "emails" / f"{case_id}.eml", path)
    return path


def _intake(env, path):
    return intake.intake_file(
        path,
        uow=env["uow"],
        storage=env["storage"],
        dispatcher=env["dispatcher"],
        parse_email=parse_eml,
        processed_dir=env["processed"],
        failed_dir=env["failed"],
    )


def _gate(env, email_id):
    return gate.process_email(
        email_id,
        uow=env["uow"],
        storage=env["storage"],
        llm=env["llm"],
        dispatcher=env["dispatcher"],
        keywords=KEYWORDS,
        parse_email=parse_eml,
    )


def _steps(env, email_id) -> list[tuple[str, str]]:
    rows = env["session"].scalars(
        select(PipelineStep)
        .where(PipelineStep.email_id == email_id)
        .order_by(PipelineStep.started_at)
    )
    return [(s.step, s.status.value) for s in rows]


# ── intake ──────────────────────────────────────────────────────────────────────


def test_new_email_is_saved_moved_and_sent(env):
    result = _intake(env, _drop(env, "01-clean-it-services"))
    assert result.outcome == "saved"
    email = env["session"].get(Email, result.email_id)
    assert email.status is EmailStatus.RECEIVED
    assert email.message_id == ANSWERS["01-clean-it-services"]["message_id"]
    assert (
        env["storage"].read(email.raw_path)
        == (SAMPLES / "emails/01-clean-it-services.eml").read_bytes()
    )
    assert result.moved_to.parent == env["processed"] and not list(env["inbox"].iterdir())
    assert env["dispatcher"].emails == [result.email_id]
    assert _steps(env, result.email_id) == [("received", "done")]


def test_repeated_message_id_is_skipped(env):
    first = _intake(env, _drop(env, "01-clean-it-services"))
    second = _intake(env, _drop(env, "01-clean-it-services"))
    assert second.outcome == "duplicate" and second.email_id == first.email_id
    assert env["dispatcher"].emails == [first.email_id]
    assert len(list(env["processed"].iterdir())) == 2  # both files moved, second renamed


def test_unreadable_file_gets_a_failed_row_and_goes_to_failed(env):
    path = env["inbox"] / "broken.eml"
    path.write_bytes(b"\x00\x01 definitely not an email")
    result = _intake(env, path)
    assert result.outcome == "failed" and result.moved_to.parent == env["failed"]
    email = env["session"].get(Email, result.email_id)
    assert email.status is EmailStatus.FAILED
    assert email.message_id.startswith("sha256:") and "Could not read" in email.status_reason
    assert env["dispatcher"].emails == []
    assert _steps(env, result.email_id) == [("received", "failed")]


# ── gate + request ──────────────────────────────────────────────────────────────


def _onboarding(env, reason="Supplier sends registration documents"):
    env["llm"].queue("gate", LlmGateDecision(decision=GateAnswer.ONBOARDING, reason=reason))


def test_onboarding_gate_creates_request_with_attachment_rows(env):
    _onboarding(env)
    email_id = _intake(env, _drop(env, "05-bad-files")).email_id
    assert _gate(env, email_id) is EmailStatus.ONBOARDING
    email = env["session"].get(Email, email_id)
    assert email.gate_method is GateMethod.LLM
    assert email.status_reason == "Supplier sends registration documents"
    assert [c["role"] for c in env["llm"].calls] == ["gate"]  # wording + files still ask the LLM

    request = env["session"].scalar(
        select(OnboardingRequest).where(OnboardingRequest.email_id == email_id)
    )
    assert request.status is RequestStatus.PENDING
    assert env["dispatcher"].requests == [request.id]
    atts = (
        env["session"].scalars(select(Attachment).where(Attachment.request_id == request.id)).all()
    )
    by_name = {a.filename: a for a in atts}
    assert list(by_name) == [f["file"] for f in ANSWERS["05-bad-files"]["files"]]
    assert by_name["company_profile.docx"].content_type.endswith("wordprocessingml.document")
    original = (SAMPLES / "cases/05-bad-files/Hollandia_insurance.pdf").read_bytes()
    stored = by_name["Hollandia_insurance.pdf"]
    assert stored.size_bytes == len(original) and len(stored.sha256) == 64
    assert env["storage"].read(stored.storage_path) == original
    assert _steps(env, email_id) == [
        ("received", "done"), ("gate", "done"), ("request_created", "done"),
        ("attachments_stored", "done"),
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        (GateAnswer.NOT_ONBOARDING, EmailStatus.NOT_ONBOARDING),
        (GateAnswer.UNSURE, EmailStatus.FLAGGED),
    ],
)
def test_llm_gate_can_turn_an_email_down(env, answer, status):
    env["llm"].queue("gate", LlmGateDecision(decision=answer, reason="Sales pitch"))
    email_id = _intake(env, _drop(env, "04-not-onboarding")).email_id
    assert _gate(env, email_id) is status
    email = env["session"].get(Email, email_id)
    assert email.gate_method is GateMethod.LLM and email.status_reason == "Sales pitch"
    assert env["llm"].calls[0]["role"] == "gate"
    assert (
        env["session"].scalar(
            select(OnboardingRequest).where(OnboardingRequest.email_id == email_id)
        )
        is None
    )
    assert env["dispatcher"].requests == []


def test_onboarding_wording_with_attachments_can_still_be_not_onboarding(env):
    """A keyword is only a hint (T66 revised 29 Nov): the LLM can turn the email down."""
    env["llm"].queue(
        "gate", LlmGateDecision(decision=GateAnswer.NOT_ONBOARDING, reason="Staff onboarding")
    )
    email_id = _intake(env, _drop(env, "05-bad-files")).email_id  # wording + 5 attachments
    assert _gate(env, email_id) is EmailStatus.NOT_ONBOARDING
    assert (
        "Onboarding keywords found: 'onboarding'" in env["llm"].calls[0]["messages"][0]["content"]
    )
    assert (
        env["session"].scalar(
            select(OnboardingRequest).where(OnboardingRequest.email_id == email_id)
        )
        is None
    )
    assert env["dispatcher"].requests == []


def test_gate_runs_once_per_email(env):
    _onboarding(env)
    email_id = _intake(env, _drop(env, "01-clean-it-services")).email_id
    _gate(env, email_id)
    assert _gate(env, email_id) is None  # redelivered message: no second request
    assert len(env["dispatcher"].requests) == 1


def test_llm_failure_marks_the_email_failed(env):
    email_id = _intake(env, _drop(env, "04-not-onboarding")).email_id  # FakeLLM has no reply queued
    with pytest.raises(Exception):  # noqa: B017
        _gate(env, email_id)
    email = env["session"].get(Email, email_id)
    assert email.status is EmailStatus.FAILED and "Gate failed" in email.status_reason
    assert ("gate", "failed") in _steps(env, email_id)


def test_request_is_claimed_once(env):
    _onboarding(env)
    email_id = _intake(env, _drop(env, "06-merged-pdf")).email_id
    _gate(env, email_id)
    request_id = env["dispatcher"].requests[0]
    with env["uow"] as uow:
        assert requests.claim_request(uow, request_id) is True
        assert requests.claim_request(uow, request_id) is False  # second message no-op
    assert env["session"].get(OnboardingRequest, request_id).status is RequestStatus.PROCESSING


# ── flagged emails ──────────────────────────────────────────────────────────────


def _flagged_email(env) -> uuid.UUID:
    env["llm"].queue("gate", LlmGateDecision(decision=GateAnswer.UNSURE, reason="Unclear"))
    email_id = _intake(env, _drop(env, "04-not-onboarding")).email_id
    _gate(env, email_id)
    return email_id


def test_officer_marks_flagged_email_onboarding(env):
    email_id = _flagged_email(env)
    request_id = flagged.mark_onboarding(
        env["uow"], email_id, officer="Demo Officer", note="Known supplier",
        storage=env["storage"], dispatcher=env["dispatcher"], parse_email=parse_eml,
    )  # fmt: skip
    email = env["session"].get(Email, email_id)
    assert email.status is EmailStatus.ONBOARDING and email.gate_method is GateMethod.OFFICER
    assert env["dispatcher"].requests == [request_id]
    decision = env["session"].scalar(select(Decision).where(Decision.email_id == email_id))
    assert (decision.action, decision.officer, decision.note) == (
        DecisionAction.MARK_ONBOARDING, "Demo Officer", "Known supplier",
    )  # fmt: skip


def test_officer_marks_flagged_email_not_onboarding(env):
    email_id = _flagged_email(env)
    flagged.mark_not_onboarding(env["uow"], email_id, officer="Demo Officer", note="Spam")
    email = env["session"].get(Email, email_id)
    assert email.status is EmailStatus.NOT_ONBOARDING and email.status_reason.endswith("Spam")
    assert env["dispatcher"].requests == []
    decision = env["session"].scalar(select(Decision).where(Decision.email_id == email_id))
    assert decision.action is DecisionAction.MARK_NOT_ONBOARDING


def test_only_flagged_emails_can_be_decided(env):
    email_id = _intake(env, _drop(env, "01-clean-it-services")).email_id
    with pytest.raises(flagged.NotFlagged):
        flagged.mark_not_onboarding(env["uow"], email_id, officer="Demo Officer", note=None)
