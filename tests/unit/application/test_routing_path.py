"""The routing path on the in-memory unit of work (D-R6): verify_request runs duplicate and
bank-change detection, the agent, confidence and routing, and routing in code wins over the
model (T13, R36)."""

from onboarding.application.use_cases.stages.verify_request import verify_request
from onboarding.domain.entities import Finding, OnboardingRequest, PipelineStep, Supplier
from onboarding.domain.enums import (
    ConfidenceLevel,
    DocType,
    FindingSource,
    RequestStatus,
    RiskCategory,
    Severity,
)
from onboarding.domain.exceptions import LLMError
from onboarding.domain.interfaces.llm import ToolTurn
from onboarding.domain.rules.extraction.document_schema import DocumentSchema
from onboarding.domain.rules.verification.agent_findings import AgentAnswer
from onboarding.domain.rules.verification.confidence import ConfidenceRules
from tests.fakes import FakeEmbedder
from tests.unit.application.conftest import build_case

RULES = ConfidenceRules(
    high_threshold=90, critical_field_target=0.9, critical_field_missing=15,
    classification_target=0.8, low_classification=10, bad_file=10, failed_check=15,
    skipped_check=5, finding={"high": 20, "medium": 10, "low": 5}, agent_failed=30,
)  # fmt: skip


def _schema(doc_type: DocType, critical: list[str], other: list[str]) -> DocumentSchema:
    fields = [
        {"name": n, "type": "iban" if n == "iban" else "text", "description": n,
         "required": True, "critical": n in critical}
        for n in [*critical, *other]
    ]  # fmt: skip
    return DocumentSchema.model_validate(
        {"doc_type": doc_type, "title": doc_type.value, "description": "d", "fields": fields}
    )


SCHEMAS = {
    DocType.REGISTRATION_FORM: _schema(
        DocType.REGISTRATION_FORM,
        ["company_name", "registration_number", "iban"],
        ["vat_number", "country"],
    ),
    DocType.BANK_LETTER: _schema(DocType.BANK_LETTER, ["account_holder", "iban"], []),
}


class NoSearch:
    def nearest(self, kind, vector, limit):
        return []

    def matching(self, kind, terms, limit):
        return []

    def chunks(self, ids):
        return {}


class AgentLLM:
    """An agent that answers at once with no findings ("all fine"), or fails."""

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    def tools(self, role, messages, tools, *, system="", max_tokens=4096):
        if self.fail:
            raise LLMError("overloaded")
        return ToolTurn("end_turn", [{"type": "text", "text": "Nothing to add."}])

    def structured(self, role, messages, schema, *, system="", max_tokens=16000):
        return AgentAnswer(findings=[], summary="All checks are fine.")


def _verify(uow, request, llm):
    with uow:
        verify_request(
            uow, request.id, llm=llm, embedder=FakeEmbedder(), search=NoSearch(),
            confidence_rules=RULES, schemas=SCHEMAS,
        )  # fmt: skip


def _request(uow) -> OnboardingRequest:
    return uow.stored(OnboardingRequest)[0]


def test_a_clean_new_supplier_is_fast_tracked(uow):
    request = build_case(uow, status=RequestStatus.PROCESSING)
    _verify(uow, request, AgentLLM())
    routed = _request(uow)
    assert routed.status is RequestStatus.FAST_TRACK
    assert routed.confidence_score == 100 and routed.confidence_level is ConfidenceLevel.HIGH
    steps = [s.step for s in uow.stored(PipelineStep)]
    assert steps == ["duplicate_check", "bank_change_check", "agent", "confidence", "routing"]


def test_a_bank_change_is_high_risk_whatever_the_agent_says(uow):
    request = build_case(uow, status=RequestStatus.PROCESSING)
    with uow:  # the same company is already a supplier, with another IBAN
        uow.suppliers.add(
            Supplier(name="Lumen Data B.V.", registration_number="74120385",
                     iban="NL47GRBK0918273645")
        )  # fmt: skip
        uow.commit()
    _verify(uow, request, AgentLLM())
    assert _request(uow).status is RequestStatus.HIGH_RISK
    findings = {(f.risk_category, f.severity) for f in uow.stored(Finding)}
    assert (RiskCategory.DUPLICATE_SUPPLIER, Severity.HIGH) in findings
    assert (RiskCategory.FINANCIAL_FRAUD, Severity.HIGH) in findings


def test_an_agent_failure_adds_a_finding_and_needs_attention(uow):
    request = build_case(uow, status=RequestStatus.PROCESSING)
    _verify(uow, request, AgentLLM(fail=True))
    assert _request(uow).status is RequestStatus.NEEDS_ATTENTION
    [finding] = uow.stored(Finding)
    assert finding.source is FindingSource.AGENT and "did not finish" in finding.message
