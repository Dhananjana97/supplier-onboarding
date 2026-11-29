"""Phase 5 against real Postgres: KB loader and hybrid search (fake embedder; live OpenAI test
skipped without a key), and the checks running at the end of process_request."""

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from onboarding.application.queries.knowledge import lookup_supplier, search_policy
from onboarding.application.use_cases.load_knowledge_base import (
    KbLoadBlocked,
    load_kb,
    supplier_text,
)
from onboarding.domain.enums import CheckOutcome, KbKind
from onboarding.domain.redaction import contains_iban
from onboarding.infrastructure.config import Settings
from onboarding.infrastructure.database.models import (
    CheckResult,
    Finding,
    KbChunk,
    PipelineStep,
    Supplier,
)
from onboarding.infrastructure.database.queries.knowledge_search import SqlKnowledgeSearch
from onboarding.infrastructure.kb_sources import read_policy, read_suppliers
from tests.fakes import FakeEmbedder
from tests.integration.conftest import SharedSessionUnitOfWork, pipeline_kwargs

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
POLICY = read_policy(ROOT / "sample_data/policy/supplier-onboarding-policy.md")
SUPPLIERS = read_suppliers(ROOT / "sample_data/suppliers.csv")


class SpyEmbedder(FakeEmbedder):
    def __init__(self):
        super().__init__()
        self.texts: list[str] = []

    def embed_documents(self, texts):
        self.texts += texts
        return super().embed_documents(texts)

    def embed_query(self, text):
        self.texts.append(text)
        return super().embed_query(text)


def _uow(session):
    return SharedSessionUnitOfWork(session)


def _search(session):
    conn = session.connection()
    return SqlKnowledgeSearch(lambda: Session(bind=conn, join_transaction_mode="create_savepoint"))


def _count(session, kind):
    return session.scalar(select(func.count()).select_from(KbChunk).where(KbChunk.kind == kind))


def test_load_seeds_suppliers_and_embeds_both_kinds_once(db_session):
    emb = SpyEmbedder()
    first = load_kb(_uow(db_session), emb, POLICY, SUPPLIERS)
    assert first == {"supplier_table": "seeded 30", "policy": "loaded 9", "suppliers": "loaded 30"}
    assert (
        _count(db_session, KbKind.POLICY_SECTION) == 9 and _count(db_session, KbKind.SUPPLIER) == 30
    )
    assert not any(
        contains_iban(t) for t in emb.texts
    )  # no bank details to the embedding provider (D-P5c)
    assert all("Vandermolen" not in t or "NL47" not in t for t in emb.texts)
    second = load_kb(_uow(db_session), SpyEmbedder(), POLICY, SUPPLIERS)
    assert second == {
        "supplier_table": "kept (table not empty)",
        "policy": "unchanged",
        "suppliers": "unchanged",
    }


def test_changed_policy_replaces_its_chunks(db_session):
    load_kb(_uow(db_session), FakeEmbedder(), POLICY, SUPPLIERS)
    changed = POLICY.replace("EUR 2,500,000", "EUR 3,000,000")
    assert load_kb(_uow(db_session), FakeEmbedder(), changed, SUPPLIERS)["policy"] == "loaded 9"
    text = db_session.scalar(select(KbChunk.text).where(KbChunk.ref == "§4.2"))
    assert "EUR 3,000,000" in text and _count(db_session, KbKind.POLICY_SECTION) == 9


def test_a_chunk_with_an_iban_stops_the_load(db_session):
    bad = POLICY.replace("## §6 Approval", "Pay to NL61 NHVB 0417 2905 31.\n\n## §6 Approval")
    with pytest.raises(KbLoadBlocked):
        load_kb(_uow(db_session), FakeEmbedder(), bad, SUPPLIERS)


def test_supplier_text_has_no_bank_details(db_session):
    load_kb(_uow(db_session), FakeEmbedder(), POLICY, SUPPLIERS)
    s = db_session.scalar(select(Supplier).where(Supplier.name == "Vandermolen Logistics B.V."))
    text = supplier_text(s)
    assert "60318274" in text and "NL853920176B01" in text
    assert s.iban not in text and "account" not in text.lower()


def test_hybrid_search_with_full_text_and_redacted_query(db_session):
    emb = SpyEmbedder()
    load_kb(_uow(db_session), emb, POLICY, SUPPLIERS)
    hits = search_policy(_search(db_session), emb, "minimum insurance cover", k=3)
    # the fake embedder's vectors carry no meaning, so only the full-text side ranks here;
    # the exact top hit is checked with live OpenAI embeddings below
    assert "§4.2" in [h.ref for h in hits] and all(h.score > 0 for h in hits)
    supplier = lookup_supplier(_search(db_session), emb, "Vandermolen 60318274", k=3)
    assert supplier[0].title == "Vandermolen Logistics B.V."
    lookup_supplier(_search(db_session), emb, "who holds NL61 NHVB 0417 2905 31?")
    assert (
        emb.texts[-1] == "who holds [IBAN_1]?"
    )  # the query sent to the embedding provider is redacted


@pytest.mark.skipif(not Settings().openai_api_key, reason="needs OPENAI_API_KEY")
def test_live_search_finds_the_right_section_and_supplier():
    """Searches the KB the stack's kb-load service embedded with OpenAI (3 query calls)."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from onboarding.infrastructure.config import get_settings
    from onboarding.infrastructure.llm.embeddings import OpenAIEmbedder

    emb = OpenAIEmbedder(Settings())
    engine = create_engine(get_settings().database_url)
    try:
        with Session(engine) as session:
            if not _count(session, KbKind.POLICY_SECTION):
                pytest.skip("KB not loaded on the stack (docker compose up kb-load)")
            search = SqlKnowledgeSearch(lambda: Session(engine))
            assert search_policy(search, emb, "What is the minimum cover?")[0].ref == "§4.2"
            assert (
                search_policy(search, emb, "A supplier wants to change its bank details")[0].ref
                == "§4.3"
            )
            assert (
                lookup_supplier(search, emb, "Van der Molen")[0].title
                == "Vandermolen Logistics B.V."
            )
    finally:
        engine.dispose()


# ── checks inside process_request ───────────────────────────────────────────────


def test_checks_run_after_assembly_with_policy_citations(db_session, tmp_path):
    from tests.integration.test_extraction_flow import AnswerKeyLLM

    load_kb(_uow(db_session), FakeEmbedder(), POLICY, SUPPLIERS)  # citation texts come from the KB
    request_id = _process(db_session, tmp_path, "02-messy-cleaning-contractor", AnswerKeyLLM)
    results = {
        (r.check_name, r.outcome)
        for r in db_session.scalars(select(CheckResult).where(CheckResult.request_id == request_id))
    }
    assert ("mandatory_documents", CheckOutcome.FAIL) in results
    assert ("minimum_cover", CheckOutcome.FAIL) in results
    assert ("form_iban_match", CheckOutcome.SKIPPED) in results
    findings = db_session.scalars(
        select(Finding).where(Finding.request_id == request_id, Finding.citation_ref == "§4.2")
    ).all()
    assert len(findings) == 1 and "EUR 2,500,000" in findings[0].citation_text
    steps = db_session.scalars(
        select(PipelineStep.step)
        .where(PipelineStep.request_id == request_id)
        .order_by(PipelineStep.started_at)
    ).all()
    assert steps[steps.index("assemble_request") + 1] == "checks"


def _process(db_session, tmp_path, case_id, llm_cls):
    import shutil

    from sqlalchemy.orm import Session

    from onboarding.application.use_cases import gate_email as gate
    from onboarding.application.use_cases import intake_email as intake
    from onboarding.application.use_cases.process_request import process_request
    from onboarding.infrastructure.document_types import load_document_schemas
    from onboarding.infrastructure.gate_config import load_keywords
    from onboarding.infrastructure.llm.redacting import RedactingLLM
    from onboarding.infrastructure.storage import LocalStorage
    from tests.fakes import onboarding_llm
    from tests.integration.test_intake_flow import FakeDispatcher

    storage, dispatcher = LocalStorage(tmp_path / "files"), FakeDispatcher()
    path = tmp_path / f"{case_id}.eml"
    shutil.copy(ROOT / "sample_data/emails" / f"{case_id}.eml", path)
    from onboarding.infrastructure.database.unit_of_work import SqlAlchemyUnitOfWork
    from onboarding.infrastructure.eml_reader import parse_eml

    email_id = intake.intake_file(
        path, uow=_uow(db_session), storage=storage, dispatcher=dispatcher, parse_email=parse_eml,
        processed_dir=tmp_path / "p", failed_dir=tmp_path / "f",
    ).email_id  # fmt: skip
    gate.process_email(
        email_id, uow=_uow(db_session), storage=storage, llm=onboarding_llm(), dispatcher=dispatcher,
        keywords=load_keywords(ROOT / "config/gate.yaml"), parse_email=parse_eml,
    )  # fmt: skip
    conn = db_session.connection()

    def sessions():
        return Session(bind=conn, join_transaction_mode="create_savepoint")

    process_request(
        dispatcher.requests[0], storage=storage, llm=RedactingLLM(llm_cls(case_id)),
        schemas=load_document_schemas(ROOT / "config/document_types"), max_workers=1,
        today=date(2026, 11, 28),
        **pipeline_kwargs(
            lambda: SqlAlchemyUnitOfWork(sessions), SqlKnowledgeSearch(sessions), FakeEmbedder()
        ),
    )  # fmt: skip
    db_session.expire_all()
    return dispatcher.requests[0]
