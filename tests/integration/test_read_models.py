"""Read-model queries for the pages (refactor step 6, D-R3) against real Postgres."""

from pathlib import Path

import pytest

from onboarding.application.use_cases.load_knowledge_base import load_kb
from onboarding.infrastructure.database.queries.case import SqlCaseQueries
from onboarding.infrastructure.database.queries.dashboard import SqlDashboardQueries
from onboarding.infrastructure.database.queries.email_live import SqlEmailLiveQueries
from onboarding.infrastructure.database.queries.inbox import SqlInboxQueries
from onboarding.infrastructure.kb_sources import read_policy, read_suppliers
from onboarding.presentation.web import view_helpers
from tests.fakes import FakeEmbedder
from tests.integration.test_extraction_flow import AnswerKeyLLM
from tests.integration.test_kb_checks import _process, _uow

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def case(db_session, tmp_path):
    load_kb(
        _uow(db_session), FakeEmbedder(),
        read_policy(ROOT / "sample_data/policy/supplier-onboarding-policy.md"),
        read_suppliers(ROOT / "sample_data/suppliers.csv"),
    )  # fmt: skip
    request_id = _process(db_session, tmp_path, "03-existing-supplier-new-iban", AnswerKeyLLM)
    db_session.commit()
    return request_id


def test_inbox_rows_filters_and_counts(case, sessions):
    queries = SqlInboxQueries(sessions)
    [row] = [r for r in queries.rows() if r["request_id"] == case]
    assert row["status"] == "onboarding" and row["request_status"] == "high_risk"
    assert row["confidence"] is not None and row["subject"]
    assert case in {r["request_id"] for r in queries.rows(queue="high_risk")}
    assert case not in {r["request_id"] for r in queries.rows(queue="fast_track")}
    assert queries.rows(status="flagged", queue="high_risk") == []
    assert queries.nav_counts()["high_risk"] >= 1


def test_dashboard_queue_and_counts(case, sessions):
    queries = SqlDashboardQueries(sessions)
    summary = queries.queue("high_risk", newest=6)
    assert summary["count"] >= 1 and summary["cases"][0]["id"] == case  # newest first
    assert queries.count(["high_risk", "fast_track"]) >= summary["count"]
    page = view_helpers.dashboard(queries, SqlInboxQueries(sessions).nav_counts())
    assert [q["value"] for q in page["queues"]] == ["fast_track", "needs_attention", "high_risk"]


def test_email_view_and_steps(case, sessions):
    case_data = SqlCaseQueries(sessions).case(case)
    queries = SqlEmailLiveQueries(sessions)
    email = queries.email(case_data["email_id"])
    assert email["request"] == {"id": case, "status": "high_risk"}
    assert [a["filename"] for a in email["attachments"]] == [
        "Registration_VanDerMolen.pdf", "bank_letter.jpg"
    ]  # fmt: skip
    steps = queries.steps(case_data["email_id"])
    assert steps[0]["step"] == "received" and steps[-1]["step"] == "routing"
    stages = view_helpers.timeline([view_helpers.step_view(s) for s in steps])
    assert [s["status"] for s in stages] == ["done", "done", "done", "done"]


def test_attachment_lookup_is_scoped_to_its_email(case, sessions):
    import uuid

    email_id = SqlCaseQueries(sessions).case(case)["email_id"]
    queries = SqlEmailLiveQueries(sessions)
    listed = queries.email(email_id)["attachments"]
    assert all(a["id"] and a["status"] for a in listed)
    pdf = next(a for a in listed if a["filename"] == "Registration_VanDerMolen.pdf")
    file = queries.attachment(email_id, pdf["id"])
    assert file["filename"] == "Registration_VanDerMolen.pdf"
    assert file["content_type"] == "application/pdf" and file["storage_path"].startswith(str(case))
    assert queries.attachment(uuid.uuid4(), pdf["id"]) is None  # another email
    assert queries.attachment(email_id, uuid.uuid4()) is None


def test_case_data_and_page(case, sessions):
    data = SqlCaseQueries(sessions).case(case)
    assert data["status"] == "high_risk" and data["routing_reasons"]
    assert {f["filename"] for f in data["files"]} == {
        "Registration_VanDerMolen.pdf", "bank_letter.jpg"
    }  # fmt: skip
    assert all(f["id"] and f["content_type"] for f in data["files"])
    fields = [f for file in data["files"] for d in file["documents"] for f in d["fields"]]
    assert any(f["name"] == "iban" and f["value"] for f in fields)
    assert {c["name"] for c in data["checks"]} >= {"mandatory_documents", "iban_checksum"}
    assert any(f["risk"] == "financial_fraud" for f in data["findings"])
    assert data["agent_step"]["step"] == "agent"
    page = view_helpers.case_page(data, {"ok": True, "reason": None, "note_required": True})
    assert page["agent"]["status"] == "done" and page["open"] and "agent_step" not in page


def test_unknown_ids_return_none(sessions):
    import uuid

    assert SqlCaseQueries(sessions).case(uuid.uuid4()) is None
    assert SqlEmailLiveQueries(sessions).email(uuid.uuid4()) is None
