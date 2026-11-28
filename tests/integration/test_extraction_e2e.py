"""Phase 4 exit test on the running stack with live Claude (skipped without a key).

Drops every Phase 2 onboarding email (fresh Message-IDs), waits for `assemble_request`, then
checks: every file read or marked failed / unsupported, the merged PDF gives 2 documents, and
fields match answers.yaml loosely (≥ 90 % — the full accuracy report is Phase 8). Also checks
that a traced call shows IBAN placeholders, not IBANs, in LangSmith (T72).
"""

import os
import time
import uuid
from pathlib import Path

import pytest
import yaml
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from onboarding.domain.enums import AttachmentStatus, DocType
from onboarding.infrastructure.config import Settings, get_settings
from onboarding.infrastructure.database.models import (
    Attachment,
    Document,
    Email,
    ExtractedField,
    OnboardingRequest,
    PipelineStep,
)
from tests.integration.test_intake_e2e import _drop

settings = Settings()
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not settings.anthropic_api_key, reason="needs ANTHROPIC_API_KEY"),
]

ROOT = Path(__file__).resolve().parents[2]
ANSWERS = yaml.safe_load((ROOT / "sample_data/answers.yaml").read_text())["cases"]
ONBOARDING = [c for c, a in ANSWERS.items() if a["email_status"] == "onboarding"]
TIMEOUT = 300


def _assembled(session: Session, message_id: str) -> OnboardingRequest | None:
    email = session.scalar(select(Email).where(Email.message_id == message_id))
    if email is None:
        return None
    request = session.scalar(
        select(OnboardingRequest).where(OnboardingRequest.email_id == email.id)
    )
    if request is None:
        return None
    done = session.scalar(
        select(PipelineStep.id).where(
            PipelineStep.request_id == request.id,
            PipelineStep.step == "assemble_request",
            PipelineStep.status == "done",
        )
    )
    return request if done else None


def test_every_onboarding_case_is_read_classified_and_extracted():
    run = uuid.uuid4().hex[:8]
    ids = {case_id: _drop(case_id, run) for case_id in ONBOARDING}
    engine = create_engine(get_settings().database_url)
    total = matched = 0
    misses = []
    try:
        with Session(engine) as session:
            deadline = time.time() + TIMEOUT
            requests = {}
            while len(requests) < len(ids) and time.time() < deadline:
                session.expire_all()
                for case_id, message_id in ids.items():
                    if case_id not in requests and (r := _assembled(session, message_id)):
                        requests[case_id] = r
                time.sleep(2)
            assert set(requests) == set(ids), f"not assembled in time: {set(ids) - set(requests)}"

            for case_id, request in requests.items():
                atts = {
                    a.filename: a
                    for a in session.scalars(
                        select(Attachment).where(Attachment.request_id == request.id)
                    )
                }
                for file_entry in ANSWERS[case_id]["files"]:
                    att = atts[file_entry["file"]]
                    expected_status = {
                        "ok": AttachmentStatus.EXTRACTED,
                        "failed": AttachmentStatus.FAILED,
                        "unsupported": AttachmentStatus.UNSUPPORTED,
                    }[file_entry["status"]]
                    assert att.status is expected_status, (case_id, att.filename, att.error)
                    docs = session.scalars(
                        select(Document)
                        .where(Document.attachment_id == att.id)
                        .order_by(Document.first_page)
                    ).all()
                    known = [d for d in docs if d.doc_type is not DocType.UNKNOWN]
                    assert [d.doc_type.value for d in known] == [
                        d["doc_type"] for d in file_entry["documents"]
                    ], (case_id, att.filename)
                    for doc, exp_doc in zip(known, file_entry["documents"], strict=True):
                        fields = {
                            f.name: f
                            for f in session.scalars(
                                select(ExtractedField).where(ExtractedField.document_id == doc.id)
                            )
                        }
                        for name, exp in exp_doc["fields"].items():
                            total += 1
                            got = fields[name]
                            ok = (
                                (got.value is None)
                                if exp is None
                                else got.normalised_value == exp["value"]
                            )
                            matched += ok
                            if not ok:
                                misses.append((case_id, att.filename, name, exp, got.value))
                assert request.supplier_category is not None or case_id == "02"
    finally:
        engine.dispose()
    assert matched / total >= 0.9, f"{matched}/{total} fields matched; misses: {misses}"


@pytest.mark.skipif(not settings.langsmith_api_key, reason="needs LANGSMITH_API_KEY")
def test_langsmith_trace_shows_placeholders_not_ibans():
    from langsmith import Client
    from langsmith.run_trees import get_cached_client

    from onboarding.infrastructure.llm.client import AnthropicLLM
    from onboarding.infrastructure.llm.redacting import RedactingLLM

    marker = f"trace-check-{uuid.uuid4().hex[:8]}"
    llm = RedactingLLM(AnthropicLLM(Settings(langsmith_tracing=True)))
    reply = llm.text(
        "gate",
        [
            {
                "role": "user",
                "content": f"{marker}: repeat this account exactly: NL61 NHVB 0417 2905 31",
            }
        ],
        max_tokens=400,
    )
    get_cached_client().flush()
    time.sleep(5)
    project = os.environ.get("LANGSMITH_PROJECT") or settings.langsmith_project
    runs = [
        r for r in Client().list_runs(project_name=project, limit=20) if marker in str(r.inputs)
    ]
    assert runs, "trace not found"
    traced = str(runs[0].inputs) + str(runs[0].outputs)
    assert "[IBAN_1]" in traced and "NHVB" not in traced
    assert "NHVB" in reply or "[IBAN" not in reply  # restored for the caller
