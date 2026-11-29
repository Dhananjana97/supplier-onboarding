"""Inbox, live view and officer actions, rendered against the test database."""

import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from onboarding.application.use_cases import gate_email as gate
from onboarding.application.use_cases import intake_email as intake
from onboarding.domain.rules.intake.gate import GateAnswer, LlmGateDecision
from onboarding.infrastructure.config import get_settings
from onboarding.infrastructure.database.models import Attachment, Decision, OnboardingRequest
from onboarding.infrastructure.eml_reader import parse_eml
from onboarding.infrastructure.gate_config import load_keywords
from onboarding.infrastructure.storage import LocalStorage
from onboarding.presentation.web import dependencies, view_helpers
from onboarding.presentation.web import main as app_module
from onboarding.presentation.web.routes import streams
from tests.fakes import FakeEmbedder, FakeLLM
from tests.integration.conftest import SharedSessionUnitOfWork, pipeline_kwargs
from tests.integration.test_intake_flow import FakeDispatcher

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
KEYWORDS = load_keywords(ROOT / "config" / "gate.yaml")


@pytest.fixture
def web(tmp_path, db_session, monkeypatch, uow_factory, search):
    conn = db_session.connection()
    monkeypatch.setattr(
        dependencies,
        "session_factory",
        lambda: lambda: Session(bind=conn, join_transaction_mode="create_savepoint"),
    )
    dispatcher = FakeDispatcher()
    monkeypatch.setattr(dependencies, "dispatcher", lambda: dispatcher)
    settings = get_settings()
    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    storage = LocalStorage(settings.storage_dir)  # the same folder the web actions read

    def drop(case_id: str, llm_answer: GateAnswer = GateAnswer.ONBOARDING):
        path = tmp_path / f"{case_id}.eml"
        shutil.copy(ROOT / "sample_data/emails" / f"{case_id}.eml", path)
        email_id = intake.intake_file(
            path, uow=SharedSessionUnitOfWork(db_session), storage=storage,
            dispatcher=dispatcher, parse_email=parse_eml, processed_dir=tmp_path / "processed", failed_dir=tmp_path / "failed",
        ).email_id  # fmt: skip
        llm = FakeLLM().queue("gate", LlmGateDecision(decision=llm_answer, reason="LLM says so"))
        gate.process_email(
            email_id,
            uow=SharedSessionUnitOfWork(db_session),
            storage=storage,
            llm=llm,
            dispatcher=dispatcher,
            keywords=KEYWORDS,
            parse_email=parse_eml,
        )
        return email_id

    return {
        "client": TestClient(app_module.app), "drop": drop, "session": db_session,
        "pipeline": pipeline_kwargs(uow_factory, search, FakeEmbedder()),
    }  # fmt: skip


def test_inbox_lists_emails_with_status_and_request(web):
    web["drop"]("01-clean-it-services")
    web["drop"]("04-not-onboarding", GateAnswer.NOT_ONBOARDING)
    page = web["client"].get("/inbox")
    assert page.status_code == 200 and 'hx-trigger="every 2s"' in page.text
    assert "New emails from the Gmail mailbox or <code>data/inbox/</code>" in page.text
    rows = web["client"].get("/inbox/rows").text
    assert "Onboarding documents - Lumen Data Systems B.V." in rows
    assert "Not onboarding" in rows and "LLM says so" in rows
    assert "Pending" in rows  # the onboarding email's case (not processed in this test)


def test_email_page_shows_steps_attachments_and_stream_script(web):
    email_id = web["drop"]("06-merged-pdf")
    page = web["client"].get(f"/emails/{email_id}")
    assert page.status_code == 200
    for text in ("Email received and saved", "Is it an onboarding request?",
                 "Attachments stored", "Scheldt_Steel_onboarding.pdf", "bank_details_export.csv",
                 f"/emails/{email_id}/stream"):  # fmt: skip
        assert text in page.text


def test_email_attachments_can_be_opened_and_downloaded(web):
    email_id = web["drop"]("06-merged-pdf")
    other_email = web["drop"]("01-clean-it-services")
    files = {
        a.filename: a
        for a in web["session"].scalars(
            select(Attachment)
            .join(OnboardingRequest, Attachment.request_id == OnboardingRequest.id)
            .where(OnboardingRequest.email_id == email_id)
        )
    }
    pdf, csv = files["Scheldt_Steel_onboarding.pdf"], files["bank_details_export.csv"]
    client = web["client"]
    page = client.get(f"/emails/{email_id}").text
    assert f"/emails/{email_id}/attachments/{pdf.id}" in page
    assert f"/emails/{email_id}/attachments/{csv.id}" in page

    r = client.get(f"/emails/{email_id}/attachments/{pdf.id}")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert len(r.content) == pdf.size_bytes
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith(
        'inline; filename="Scheldt_Steel_onboarding.pdf"'
    )
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "private, no-store"

    r = client.get(f"/emails/{email_id}/attachments/{csv.id}")
    assert r.status_code == 200 and r.headers["content-disposition"].startswith("attachment;")

    assert client.get(f"/emails/{other_email}/attachments/{pdf.id}").status_code == 404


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


def test_stream_snapshot_renders_the_timeline(web):
    email_id = web["drop"]("01-clean-it-services")
    email, steps = streams.snapshot(email_id)
    assert email["status"] == "onboarding"
    assert [s["step"] for s in steps][:2] == ["received", "gate"]
    html = dependencies.templates.get_template("_timeline.html").render(
        stages=view_helpers.timeline(steps)
    )
    assert "Intake" in html and "Is it an onboarding request?" in html and "llm" in html


def test_case_page_shows_files_documents_fields_and_findings(web):
    from onboarding.application.use_cases.process_request import process_request
    from onboarding.infrastructure.document_types import load_document_schemas
    from onboarding.infrastructure.llm.redacting import RedactingLLM
    from tests.integration.test_extraction_flow import AnswerKeyLLM

    email_id = web["drop"]("05-bad-files")
    session = web["session"]
    request_id = session.scalar(
        select(OnboardingRequest.id).where(OnboardingRequest.email_id == email_id)
    )
    process_request(
        request_id,
        storage=LocalStorage(get_settings().storage_dir),
        llm=RedactingLLM(AnswerKeyLLM("05-bad-files")),
        schemas=load_document_schemas(ROOT / "config" / "document_types"),
        max_workers=1,
        **web["pipeline"],
    )
    page = web["client"].get(f"/requests/{request_id}")
    assert page.status_code == 200
    for text in ("Hollandia Packaging B.V.", "HL-GL-2025-097215", "NL79NHVB0738291046",
                 "could not be read", "not a supported type", "Raw materials", "Source",
                 "Policy checks", "Mandatory documents"):  # fmt: skip
        assert text in page.text, text
    assert f"/emails/{email_id}/attachments/" in page.text
    assert web["client"].get("/requests/00000000-0000-0000-0000-000000000000").status_code == 404
    assert f"/requests/{request_id}" in web["client"].get("/inbox/rows").text


def test_dashboard_inbox_filters_and_nav_counts(web):
    web["drop"]("01-clean-it-services")
    web["drop"]("04-not-onboarding", GateAnswer.UNSURE)  # flagged
    web["drop"]("05-bad-files")
    client = web["client"]
    dash = client.get("/")
    assert dash.status_code == 200 and "Fast-track" in dash.text and "High risk" in dash.text
    flagged = client.get("/inbox/rows?status=flagged").text
    assert "Grow your B2B leads" in flagged and "Lumen" not in flagged
    empty = client.get("/inbox/rows?status=failed").text  # nothing failed in this test
    assert "Send one to the Gmail mailbox, copy an .eml file into data/inbox/" in empty
    pending = client.get("/inbox/rows?queue=pending").text  # not a filter value → ignored
    assert "Lumen" in pending
    counts = client.get("/nav/counts").text
    assert "1 flagged" in counts and "need attention" in counts and "high risk" in counts
    assert client.get("/static/app.css").status_code == 200
