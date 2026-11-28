"""Phase 7 exit test on the running stack (live Claude; skipped without a key): through the web
endpoints, approve case 1, see approval refused on case 2, correct a field and reject it, and ask
case 3's chat "Why is this High risk?" — streamed, cited, IBANs real for the officer and absent
from the chat's trace."""

import json
import os
import time
import uuid

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from onboarding.domain.enums import DecisionAction, RequestStatus
from onboarding.domain.redaction import contains_iban
from onboarding.infrastructure.config import Settings, get_settings
from onboarding.infrastructure.database.models import (
    ChatMessage,
    Decision,
    Document,
    Email,
    ExtractedField,
    OnboardingRequest,
    PipelineStep,
    Supplier,
)
from tests.integration.test_intake_e2e import _drop

settings = Settings()
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not settings.anthropic_api_key, reason="needs ANTHROPIC_API_KEY"),
]
APP = f"http://localhost:{os.environ.get('APP_PORT', '8010')}"
TIMEOUT = 300


def _routed(session, message_id):
    request = session.scalar(
        select(OnboardingRequest).join(Email).where(Email.message_id == message_id)
    )
    if request and session.scalar(select(PipelineStep.id).where(
        PipelineStep.request_id == request.id, PipelineStep.step == "routing", PipelineStep.status == "done",
    )):  # fmt: skip
        return request
    return None


def _remove_suppliers_created_by(engine, request_ids) -> None:
    """Cleanup: the approval in this test adds Lumen to the shared dev supplier list; left there,
    every later run would flag case 1 as a duplicate. Remove the rows (and KB chunks) it created."""
    from sqlalchemy import delete

    from onboarding.infrastructure.database.models import KbChunk

    if not request_ids:
        return
    with Session(engine) as session:
        created = session.scalars(
            select(Supplier).where(Supplier.source_request_id.in_(request_ids))
        ).all()
        for s in created:
            session.execute(delete(KbChunk).where(KbChunk.ref == str(s.id)))
            session.delete(s)
        session.commit()


def test_review_and_chat_through_the_web():
    run = uuid.uuid4().hex[:8]
    ids = {
        c: _drop(c, run)
        for c in (
            "01-clean-it-services",
            "02-messy-cleaning-contractor",
            "03-existing-supplier-new-iban",
        )
    }
    engine = create_engine(get_settings().database_url)
    client = httpx.Client(base_url=APP, timeout=30, follow_redirects=False)
    routed: dict = {}
    try:
        with Session(engine) as session:
            deadline = time.time() + TIMEOUT
            while len(routed) < 3 and time.time() < deadline:
                session.expire_all()
                for c, mid in ids.items():
                    if c not in routed and (r := _routed(session, mid)):
                        routed[c] = r.id
                time.sleep(3)
            assert len(routed) == 3, "cases not routed in time"
            r1, r2, r3 = (routed[c] for c in ids)

            # case 1: approve → supplier added
            assert client.post(f"/requests/{r1}/approve", data={"note": ""}).status_code == 303
            session.expire_all()
            assert session.get(OnboardingRequest, r1).status is RequestStatus.APPROVED
            assert session.scalar(
                select(Supplier).where(Supplier.source_request_id == r1)
            ).name.startswith("Lumen")

            # case 2: approve refused (missing bank letter), correct a field, reject with a note
            refused = client.post(f"/requests/{r2}/approve", data={"note": "x"})
            assert "mandatory+document" in refused.headers["location"].replace("%20", "+")
            field = session.scalar(select(ExtractedField).join(Document).where(
                Document.request_id == r2, ExtractedField.name == "contact_phone"))  # fmt: skip
            client.post(
                f"/requests/{r2}/fields/{field.id}/correct",
                data={"value": "+31 6 4127 9930", "note": "Intl format"},
            )
            client.post(
                f"/requests/{r2}/reject", data={"note": "Ask for bank letter and higher cover"}
            )
            session.expire_all()
            assert session.get(OnboardingRequest, r2).status is RequestStatus.REJECTED
            actions = [
                d.action
                for d in session.scalars(
                    select(Decision).where(Decision.request_id == r2).order_by(Decision.created_at)
                )
            ]
            assert actions == [DecisionAction.CORRECT, DecisionAction.REJECT]
            page = client.get(f"/requests/{r2}").text
            assert (
                "+31 6 4127 9930" in page
                and "Intl format" in page
                and "Decisions are final" in page
            )

            # case 3: chat
            mid = client.post(
                f"/requests/{r3}/chat", data={"question": "Why is this High risk?"}
            ).json()["message_id"]
            events = []
            with client.stream("GET", f"/requests/{r3}/chat/{mid}/stream", timeout=180) as stream:
                current = None
                for line in stream.iter_lines():
                    if line.startswith("event:"):
                        current = line.split(":", 1)[1].strip()
                    elif line.startswith("data:"):
                        events.append((current, json.loads(line[5:])))
            kinds = [k for k, _ in events]
            assert kinds.count("text") > 1 and kinds[-1] == "done", kinds[-3:]
            done = events[-1][1]
            # grounded: at least one checked policy or supplier citation (any section — the
            # model's wording varies between runs; decided 28 Nov)
            assert any(c["kind"] in ("policy", "supplier") for c in done["citations"]), done[
                "citations"
            ]
            session.expire_all()
            reply = session.scalar(
                select(ChatMessage).where(
                    ChatMessage.request_id == r3, ChatMessage.role == "assistant"
                )
            )
            trace_url = reply.langsmith_trace_url
    finally:
        client.close()
        _remove_suppliers_created_by(engine, list(routed.values()))
        engine.dispose()

    if trace_url and settings.langsmith_api_key:
        from langsmith import Client

        time.sleep(5)
        trace_id = trace_url.split("/trace/")[1].split("/")[0]
        runs = [r for r in Client().list_runs(trace_id=trace_id) if r.run_type == "llm"]
        assert runs and not any(contains_iban(str(r.inputs)) for r in runs)
