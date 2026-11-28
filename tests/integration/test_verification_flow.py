"""Phase 6 through process_request on real Postgres: every sample case lands in its queue with
confidence and reasons; case 3 gets both code findings; an agent that searches and cites is kept,
an uncited one dropped; an agent failure routes to Needs attention. Fake LLM + fake embedder."""

import re
from pathlib import Path

import pytest
from sqlalchemy import select

from onboarding.application.use_cases.load_knowledge_base import load_kb
from onboarding.domain.enums import (
    CitationKind,
    ConfidenceLevel,
    FindingSource,
    RequestStatus,
    RiskCategory,
)
from onboarding.domain.interfaces.llm import ToolTurn
from onboarding.infrastructure.database.models import Finding, OnboardingRequest, PipelineStep
from onboarding.infrastructure.kb_sources import read_policy, read_suppliers
from tests.fakes import FakeEmbedder
from tests.integration.test_extraction_flow import AnswerKeyLLM
from tests.integration.test_kb_checks import _process, _uow

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def kb(db_session):
    load_kb(
        _uow(db_session), FakeEmbedder(),
        read_policy(ROOT / "sample_data/policy/supplier-onboarding-policy.md"),
        read_suppliers(ROOT / "sample_data/suppliers.csv"),
    )  # fmt: skip
    return db_session


def _findings(session, request_id):
    return session.scalars(select(Finding).where(Finding.request_id == request_id)).all()


@pytest.mark.parametrize(
    ("case_id", "queue"),
    [("01-clean-it-services", RequestStatus.FAST_TRACK),
     ("02-messy-cleaning-contractor", RequestStatus.NEEDS_ATTENTION),
     ("03-existing-supplier-new-iban", RequestStatus.HIGH_RISK),
     ("05-bad-files", RequestStatus.NEEDS_ATTENTION),
     ("06-merged-pdf", RequestStatus.NEEDS_ATTENTION)],  # B43: CSV bank export fails in code
)  # fmt: skip
def test_each_sample_case_lands_in_its_queue(kb, tmp_path, case_id, queue):
    request_id = _process(kb, tmp_path, case_id, AnswerKeyLLM)
    request = kb.get(OnboardingRequest, request_id)
    assert request.status is queue
    assert request.confidence_score is not None and request.confidence_reasons
    if queue is RequestStatus.FAST_TRACK:
        assert request.confidence_level is ConfidenceLevel.HIGH and request.confidence_score >= 90
    steps = kb.scalars(
        select(PipelineStep.step)
        .where(PipelineStep.request_id == request_id)
        .order_by(PipelineStep.started_at)
    ).all()
    assert steps[-5:] == ["duplicate_check", "bank_change_check", "agent", "confidence", "routing"]


def test_case_3_has_duplicate_and_bank_change_findings_citing_the_supplier(kb, tmp_path):
    request_id = _process(kb, tmp_path, "03-existing-supplier-new-iban", AnswerKeyLLM)
    found = {
        (f.risk_category, f.citation_kind)
        for f in _findings(kb, request_id)
        if f.source is FindingSource.CHECK
    }
    assert (RiskCategory.DUPLICATE_SUPPLIER, CitationKind.SUPPLIER) in found
    assert (RiskCategory.FINANCIAL_FRAUD, CitationKind.SUPPLIER) in found
    bank = next(
        f
        for f in _findings(kb, request_id)
        if f.risk_category is RiskCategory.FINANCIAL_FRAUD
        and f.citation_kind is CitationKind.SUPPLIER
    )
    assert "NL47GRBK0918273645" in bank.message and "NL52GRBK0551027384" in bank.message
    assert "Vandermolen Logistics B.V." in bank.citation_text


class ToolUsingLLM(AnswerKeyLLM):
    """Searches the supplier list, then reports one cited and one uncited finding."""

    def __init__(self, case_id):
        super().__init__(case_id)
        self.turn = 0

    def tools(self, role, messages, tools, *, system="", max_tokens=0):
        self.turn += 1
        if self.turn == 1:
            return ToolTurn(
                "tool_use",
                [
                    {
                        "type": "tool_use",
                        "id": "t1",
                        "name": "lookup_supplier",
                        "input": {"query": "Lumen Data"},
                    }
                ],
            )
        self.last_tool_result = messages[-1]["content"][0]["content"]
        return ToolTurn("end_turn", [{"type": "text", "text": "done"}])

    def structured(self, role, messages, schema, **kw):
        if role != "agent":
            return super().structured(role, messages, schema, **kw)
        return schema(findings=[
            {"risk_category": "compliance", "severity": "low", "message": "Exceptions need the manager (cited)",
             "citation_kind": "policy", "citation_ref": "§4.4"},
            {"risk_category": "compliance", "severity": "high", "message": "Invented rule",
             "citation_kind": "policy", "citation_ref": "§12"},
        ], summary="Looked up the supplier.")  # fmt: skip


def test_agent_tool_results_are_logged_and_uncited_findings_dropped(kb, tmp_path):
    request_id = _process(kb, tmp_path, "01-clean-it-services", ToolUsingLLM)
    agent = kb.scalar(
        select(PipelineStep).where(
            PipelineStep.request_id == request_id, PipelineStep.step == "agent"
        )
    )
    call = agent.detail["tool_calls"][0]
    assert (
        call["tool"] == "lookup_supplier"
        and call["results"]
        and "supplier_id" in call["results"][0]
    )
    assert agent.detail["kept"] == ["Exceptions need the manager (cited)"]
    assert "dropped: no valid citation" in agent.detail["dropped"][0]
    agent_findings = [f for f in _findings(kb, request_id) if f.source is FindingSource.AGENT]
    assert [(f.citation_ref, f.citation_text is not None) for f in agent_findings] == [
        ("§4.4", True)
    ]
    # a low finding alone doesn't block Fast-track (D-P6i)
    assert kb.get(OnboardingRequest, request_id).status is RequestStatus.FAST_TRACK


class FailingAgentLLM(AnswerKeyLLM):
    def tools(self, *a, **k):
        raise RuntimeError("model overloaded")


def test_agent_failure_adds_a_finding_and_routes_to_needs_attention(kb, tmp_path):
    request_id = _process(kb, tmp_path, "01-clean-it-services", FailingAgentLLM)
    request = kb.get(OnboardingRequest, request_id)
    assert request.status is RequestStatus.NEEDS_ATTENTION
    assert any(
        re.search("did not finish.*overloaded", f.message) for f in _findings(kb, request_id)
    )
    assert any("Verification agent did not finish" in r for r in request.confidence_reasons)
