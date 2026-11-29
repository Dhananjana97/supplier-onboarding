"""Every sample case end to end on recorded responses — no API key (T20, D-P9h): intake → gate →
reading → extraction → checks → agent → confidence → routing, asserted against answers.yaml.
Re-record with `uv run pytest -m integration tests/integration/test_pipeline_replay.py --record`
(everything) or `--record-missing` (only calls with no recording yet, e.g. after one prompt change)."""

import json
from pathlib import Path

import pytest
import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from onboarding.application.evaluation.collect import collect_case
from onboarding.application.evaluation.runner import run_email
from onboarding.application.use_cases.load_knowledge_base import load_kb
from onboarding.domain.redaction import contains_iban
from onboarding.infrastructure.config import Settings
from onboarding.infrastructure.database.models import Finding
from onboarding.infrastructure.document_types import load_document_schemas
from onboarding.infrastructure.gate_config import load_keywords
from onboarding.infrastructure.kb_sources import read_policy, read_suppliers
from onboarding.infrastructure.llm.recording import RecordingEmbedder, RecordingLLM, pinned_models
from onboarding.infrastructure.llm.redacting import RedactingLLM
from onboarding.presentation import bootstrap
from tests.integration.conftest import SharedSessionUnitOfWork

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
RECORDINGS = ROOT / "tests" / "recordings"
ANSWERS = yaml.safe_load((ROOT / "sample_data/answers.yaml").read_text())["cases"]
SCHEMAS = load_document_schemas(ROOT / "config/document_types")
KEYWORDS = load_keywords(ROOT / "config/gate.yaml")


def _providers(record: bool, folder: Path, missing_only: bool = False):
    settings = Settings()
    if record:
        from onboarding.infrastructure.llm.client import AnthropicLLM
        from onboarding.infrastructure.llm.embeddings import OpenAIEmbedder

        llm, emb = AnthropicLLM(settings), OpenAIEmbedder(settings)
    else:
        llm = emb = None
    # replay ignores .env models
    pins = pinned_models(RECORDINGS, settings, record=record, missing_only=missing_only)
    return (
        RecordingLLM(
            folder, llm, model_of=lambda role: pins["llm"][role], missing_only=missing_only,
            live_model_of=settings.model_for,
        ),
        RecordingEmbedder(
            folder, emb, pins["embedding_model"], pins["embedding_dimensions"],
            missing_only=missing_only,
        ),
    )  # fmt: skip


@pytest.mark.parametrize("case_id", list(ANSWERS))
def test_case_end_to_end_on_recordings(case_id, db_session, tmp_path, request):
    missing_only = request.config.getoption("--record-missing")
    record = request.config.getoption("--record") or missing_only
    conn = db_session.connection()

    def factory():
        return Session(bind=conn, join_transaction_mode="create_savepoint")

    _, kb_embedder = _providers(record, RECORDINGS / "_kb", missing_only)
    load_kb(SharedSessionUnitOfWork(db_session), kb_embedder, read_policy(ROOT / "sample_data/policy/supplier-onboarding-policy.md"),
            read_suppliers(ROOT / "sample_data/suppliers.csv"))  # fmt: skip
    llm, embedder = _providers(record, RECORDINGS / case_id, missing_only)
    deps = bootstrap.pipeline(factory, llm_=RedactingLLM(llm), embedder_=embedder)
    assert deps.schemas == SCHEMAS and deps.keywords == KEYWORDS  # the files the app loads
    run = run_email(
        ROOT / "sample_data/emails" / f"{case_id}.eml", work_dir=tmp_path, deps=deps,
        storage_for=bootstrap.storage,
    )  # fmt: skip
    db_session.expire_all()
    fields, case = collect_case(
        bootstrap.unit_of_work(factory), case_id, ANSWERS[case_id], run, SCHEMAS, llm.calls
    )

    assert case.email_status == ANSWERS[case_id]["email_status"]
    assert case.queue == ANSWERS[case_id]["queue"], (case.confidence, case.critical_wrong)
    if fields:
        correct = sum(f.outcome == "correct" for f in fields)
        assert correct / len(fields) >= 0.9, [f for f in fields if f.outcome != "correct"]
        assert not [f for f in fields if f.outcome == "invented"]
    if case.queue in ("needs_attention", "high_risk"):
        assert db_session.scalars(
            select(Finding).where(Finding.request_id == run.request_id)
        ).first()


def test_no_recording_holds_an_iban():
    """Placeholders only (T72) — except the answer to a call that sent an image (R49b gap)."""
    files = list(RECORDINGS.rglob("*.json"))
    assert files, "no recordings — run the eval with --record"
    leaks = [
        f.name
        for f in files
        if contains_iban(f.read_text()) and not json.loads(f.read_text()).get("image_call")
    ]
    assert leaks == []
