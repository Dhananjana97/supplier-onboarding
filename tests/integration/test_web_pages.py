"""Inbox, live view and officer actions, rendered against the test database."""

import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from onboarding.application import gate, intake
from onboarding.domain.gate import GateAnswer, LlmGateDecision
from onboarding.infrastructure.gate_config import load_keywords
from onboarding.infrastructure.models import Decision, OnboardingRequest
from onboarding.infrastructure.storage import LocalStorage
from onboarding.web import app as app_module
from tests.fakes import FakeEmbedder, FakeLLM
from tests.integration.test_intake_flow import FakeDispatcher

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
KEYWORDS = load_keywords(ROOT / "config" / "gate.yaml")


@pytest.fixture
def web(tmp_path, db_session, monkeypatch):
    conn = db_session.connection()
    monkeypatch.setattr(
        app_module,
        "sync_sessionmaker",
        lambda: lambda: Session(bind=conn, join_transaction_mode="create_savepoint"),
    )
    dispatcher = FakeDispatcher()
    monkeypatch.setattr(app_module, "_dispatcher", lambda: dispatcher)
    settings = app_module.get_settings()
    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    storage = LocalStorage(settings.storage_dir)  # the same folder the web actions read

    def drop(case_id: str, llm_answer: GateAnswer | None = None):
        path = tmp_path / f"{case_id}.eml"
        shutil.copy(ROOT / "sample_data/emails" / f"{case_id}.eml", path)
        email_id = intake.intake_file(
            path, session=db_session, storage=storage, dispatcher=dispatcher,
            processed_dir=tmp_path / "processed", failed_dir=tmp_path / "failed",
        ).email_id  # fmt: skip
        llm = FakeLLM()
        if llm_answer:
            llm.queue("gate", LlmGateDecision(decision=llm_answer, reason="LLM says so"))
        gate.process_email(
            email_id,
            session=db_session,
            storage=storage,
            llm=llm,
            dispatcher=dispatcher,
            keywords=KEYWORDS,
        )
        return email_id

    return {"client": TestClient(app_module.app), "drop": drop, "session": db_session}


def test_inbox_lists_emails_with_status_and_request(web):
    web["drop"]("01-clean-it-services")
    web["drop"]("04-not-onboarding", GateAnswer.NOT_ONBOARDING)
    page = web["client"].get("/")
    assert page.status_code == 200 and 'hx-trigger="every 2s"' in page.text
    rows = web["client"].get("/inbox/rows").text
    assert "Onboarding documents - Lumen Data Systems B.V." in rows
    assert "not onboarding" in rows and "LLM says so" in rows
    assert "pending" in rows  # request status of the onboarding email


def test_email_page_shows_steps_attachments_and_stream_script(web):
    email_id = web["drop"]("06-merged-pdf")
    page = web["client"].get(f"/emails/{email_id}")
    assert page.status_code == 200
    for text in ("Email received and saved", "Is it an onboarding request?",
                 "Attachments stored", "Scheldt_Steel_onboarding.pdf", "bank_details_export.csv",
                 f"/emails/{email_id}/stream"):  # fmt: skip
        assert text in page.text


def test_flagged_email_shows_buttons_and_can_be_marked(web):
    email_id = web["drop"]("04-not-onboarding", GateAnswer.UNSURE)
    page = web["client"].get(f"/emails/{email_id}").text
    assert "needs your decision" in page and "Mark onboarding" in page
    r = web["client"].post(
        f"/emails/{email_id}/mark-not-onboarding", data={"note": "Sales email"},
        follow_redirects=False,
    )  # fmt: skip
    assert r.status_code == 303
    web["session"].expire_all()
    decision = web["session"].query(Decision).filter_by(email_id=email_id).one()
    assert decision.officer == "Demo Officer" and decision.note == "Sales email"
    again = web["client"].post(f"/emails/{email_id}/mark-onboarding", data={"note": ""})
    assert again.status_code == 409  # no longer flagged


def test_unknown_email_is_404(web):
    assert web["client"].get("/emails/00000000-0000-0000-0000-000000000000").status_code == 404


def test_stream_snapshot_renders_steps(web):
    email_id = web["drop"]("01-clean-it-services")
    email, steps = app_module._snapshot(email_id)
    assert email["status"] == "onboarding"
    assert [s["step"] for s in steps][:2] == ["received", "gate"]
    html = app_module.templates.get_template("_step.html").render(step=steps[1])
    assert f'id="step-{steps[1]["id"]}"' in html and "rules" in html


def test_case_page_shows_files_documents_fields_and_findings(web):
    from onboarding.application.process_request import process_request
    from onboarding.infrastructure.document_types import load_document_schemas
    from onboarding.infrastructure.llm.redacting import RedactingLLM
    from tests.integration.test_extraction_flow import AnswerKeyLLM

    email_id = web["drop"]("05-bad-files")
    session = web["session"]
    request_id = session.scalar(
        select(OnboardingRequest.id).where(OnboardingRequest.email_id == email_id)
    )
    conn = session.connection()
    process_request(
        request_id,
        session_factory=lambda: Session(bind=conn, join_transaction_mode="create_savepoint"),
        storage=LocalStorage(app_module.get_settings().storage_dir),
        llm=RedactingLLM(AnswerKeyLLM("05-bad-files")),
        schemas=load_document_schemas(ROOT / "config" / "document_types"),
        max_workers=1,
        embedder=FakeEmbedder(),
    )
    page = web["client"].get(f"/requests/{request_id}")
    assert page.status_code == 200
    for text in ("Hollandia Packaging B.V.", "HL-GL-2025-097215", "NL79NHVB0738291046",
                 "could not be read", "not a supported type", "raw materials", "Source quote",
                 "Policy checks", "mandatory documents"):  # fmt: skip
        assert text in page.text, text
    assert web["client"].get("/requests/00000000-0000-0000-0000-000000000000").status_code == 404
    assert f"/requests/{request_id}" in web["client"].get("/inbox/rows").text
