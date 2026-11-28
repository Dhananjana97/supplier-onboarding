"""Phase 6 exit test on the running stack with live Claude (skipped without a key; kb-load must
have run): every onboarding sample lands in its queue, case 3 has the duplicate and bank-change
findings, each request has confidence + a trace link, and the trace holds no IBAN."""

import time
import uuid
from pathlib import Path

import pytest
import yaml
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from onboarding.domain.enums import CitationKind, RiskCategory
from onboarding.domain.redaction import contains_iban
from onboarding.infrastructure.config import Settings, get_settings
from onboarding.infrastructure.database.models import (
    Email,
    Finding,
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
TIMEOUT = 420


def _routed(session, message_id):
    request = session.scalar(
        select(OnboardingRequest).join(Email).where(Email.message_id == message_id)
    )
    if request is None:
        return None
    done = session.scalar(select(PipelineStep.id).where(
        PipelineStep.request_id == request.id, PipelineStep.step == "routing", PipelineStep.status == "done",
    ))  # fmt: skip
    return request if done else None


def test_samples_are_routed_with_confidence_and_trace():
    run = uuid.uuid4().hex[:8]
    ids = {case_id: _drop(case_id, run) for case_id in ONBOARDING}
    engine = create_engine(get_settings().database_url)
    try:
        with Session(engine) as session:
            routed, deadline = {}, time.time() + TIMEOUT
            while len(routed) < len(ids) and time.time() < deadline:
                session.expire_all()
                for case_id, mid in ids.items():
                    if case_id not in routed and (r := _routed(session, mid)):
                        routed[case_id] = r
                time.sleep(3)
            assert set(routed) == set(ids), f"not routed in time: {set(ids) - set(routed)}"
            for case_id, request in routed.items():
                assert request.status.value == ANSWERS[case_id]["queue"], (
                    case_id, request.confidence_reasons,
                    [f.message for f in session.scalars(select(Finding).where(Finding.request_id == request.id))],
                )  # fmt: skip
                assert request.confidence_score is not None and request.confidence_reasons
                if settings.langsmith_tracing:
                    assert request.langsmith_trace_url, case_id
            case3 = routed["03-existing-supplier-new-iban"]
            kinds = {
                (f.risk_category, f.citation_kind)
                for f in session.scalars(select(Finding).where(Finding.request_id == case3.id))
            }
            assert (RiskCategory.DUPLICATE_SUPPLIER, CitationKind.SUPPLIER) in kinds
            assert (RiskCategory.FINANCIAL_FRAUD, CitationKind.SUPPLIER) in kinds
            trace_url = case3.langsmith_trace_url
    finally:
        engine.dispose()

    if trace_url and settings.langsmith_api_key:  # no IBAN anywhere in the request's LLM runs
        from langsmith import Client

        trace_id = trace_url.split("/trace/")[1].split("/")[0]  # …/trace/<id>/run/<id>?…
        time.sleep(5)
        runs = list(Client().list_runs(trace_id=trace_id, run_type="llm"))
        assert runs, "no LLM runs in the trace"
        for r in runs:
            assert not contains_iban(str(r.inputs)), f"IBAN in trace run {r.name}"
