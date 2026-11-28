"""Phase 5 exit test on the running stack (live Claude; kb-load must have run): case 2 gets its
check results and policy-cited findings, visible on the case page."""

import os
import time
import uuid
from pathlib import Path

import httpx
import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from onboarding.domain.enums import KbKind
from onboarding.infrastructure.config import Settings, get_settings
from onboarding.infrastructure.database.models import (
    CheckResult,
    Email,
    Finding,
    KbChunk,
    OnboardingRequest,
    PipelineStep,
)
from tests.integration.test_intake_e2e import _drop

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not Settings().anthropic_api_key, reason="needs ANTHROPIC_API_KEY"),
]
ROOT = Path(__file__).resolve().parents[2]
APP_URL = f"http://localhost:{os.environ.get('APP_PORT', '8010')}"
TIMEOUT = 240


def test_case_2_checks_and_cited_findings_on_the_stack():
    engine = create_engine(get_settings().database_url)
    try:
        with Session(engine) as session:
            assert (
                session.scalar(
                    select(func.count())
                    .select_from(KbChunk)
                    .where(KbChunk.kind == KbKind.POLICY_SECTION)
                )
                == 9
            ), "run the kb-load service first (docker compose up kb-load)"
            message_id = _drop("02-messy-cleaning-contractor", uuid.uuid4().hex[:8])
            deadline, request = time.time() + TIMEOUT, None
            while time.time() < deadline:
                session.expire_all()
                request = session.scalar(
                    select(OnboardingRequest).join(Email).where(Email.message_id == message_id)
                )
                if request and session.scalar(select(PipelineStep.id).where(
                    PipelineStep.request_id == request.id, PipelineStep.step == "checks",
                    PipelineStep.status == "done",
                )):  # fmt: skip
                    break
                time.sleep(2)
            else:
                pytest.fail("checks did not run in time")
            outcomes = {
                (c.check_name, c.outcome.value)
                for c in session.scalars(
                    select(CheckResult).where(CheckResult.request_id == request.id)
                )
            }
            assert {("mandatory_documents", "fail"), ("minimum_cover", "fail"),
                    ("insurance_validity", "pass")} <= outcomes  # fmt: skip
            cited = session.scalars(
                select(Finding).where(
                    Finding.request_id == request.id, Finding.citation_kind == "policy"
                )
            ).all()
            assert {f.citation_ref for f in cited} == {"§3", "§4.2"}
            assert all(f.citation_text for f in cited)
            page = httpx.get(f"{APP_URL}/requests/{request.id}", timeout=10).text
            assert "Policy checks" in page and "EUR 2,500,000 minimum" in page
    finally:
        engine.dispose()
