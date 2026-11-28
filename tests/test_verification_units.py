"""Phase 6 pure pieces: duplicates, bank change, agent-finding validation, confidence, routing
(the model cannot override it), tool registry, tool-call redaction, and the agent graph."""

from pathlib import Path

import pytest

from onboarding.application.agent.graph import MAX_TURNS, AgentFailed, run_agent
from onboarding.application.agent.tools import Tool, ToolContext, all_tools
from onboarding.domain.enums import (
    CitationKind,
    ConfidenceLevel,
    RequestStatus,
    RiskCategory,
    Severity,
)
from onboarding.domain.interfaces.llm import ToolTurn
from onboarding.domain.rules.verification.agent_findings import (
    AgentAnswer,
    AgentFinding,
    validate_findings,
)
from onboarding.domain.rules.verification.bank_change import find_bank_changes
from onboarding.domain.rules.verification.confidence import Signals, score
from onboarding.domain.rules.verification.duplicates import (
    KnownSupplier,
    RequestIdentity,
    find_duplicates,
)
from onboarding.domain.rules.verification.routing import RouteFinding, RouteSignals, route
from onboarding.infrastructure.kb_sources import load_confidence_rules
from onboarding.infrastructure.llm.redacting import RedactingLLM, RedactionBlocked

ROOT = Path(__file__).resolve().parents[1]
RULES = load_confidence_rules(ROOT / "config" / "confidence.yaml")

VANDERMOLEN = KnownSupplier(
    "s-1",
    "Vandermolen Logistics B.V.",
    "60318274",
    "NL853920176B01",
    "NL47GRBK0918273645",
    "active",
)
OTHER = KnownSupplier(
    "s-2", "Gelder Warehousing B.V.", "11111111", "NL811111111B01", "NL17GRBK0776811616", "active"
)

# ── duplicates and bank change (D-P6b, D-P6c) ───────────────────────────────────


def test_case_3_matches_on_registration_and_vat_and_has_a_bank_change():
    request = RequestIdentity("Van der Molen Logistiek B.V.", "60318274", "NL853920176B01",
                              ["NL52 GRBK 0551 0273 84", "NL52GRBK0551027384"])  # fmt: skip
    matches = find_duplicates(request, [VANDERMOLEN, OTHER])
    assert [m.supplier.id for m in matches] == ["s-1"]
    assert matches[0].reasons == ["registration number 60318274", "VAT number NL853920176B01"]
    changes = find_bank_changes(matches, request.ibans)
    assert [(c.old_iban, c.new_iban) for c in changes] == [
        ("NL47GRBK0918273645", "NL52GRBK0551027384")
    ]


def test_new_supplier_has_no_match_and_same_iban_is_no_change():
    lumen = RequestIdentity(
        "Lumen Data Systems B.V.", "74120385", "NL859201734B01", ["NL61NHVB0417290531"]
    )
    assert find_duplicates(lumen, [VANDERMOLEN, OTHER]) == []
    same = RequestIdentity("Vandermolen Logistics BV", None, None, ["NL47 GRBK 0918 2736 45"])
    matches = find_duplicates(same, [VANDERMOLEN])
    assert matches[0].reasons == ["IBAN", "name 'Vandermolen Logistics B.V.'"]
    assert find_bank_changes(matches, same.ibans) == []


def test_name_only_match():
    request = RequestIdentity("GELDER WAREHOUSING BV", "99999999", None, [])
    assert [m.reasons for m in find_duplicates(request, [OTHER])] == [
        ["name 'Gelder Warehousing B.V.'"]
    ]


# ── agent findings (D-P6e) ──────────────────────────────────────────────────────


def _finding(kind, ref, category=RiskCategory.COMPLIANCE):
    return AgentFinding(risk_category=category, severity=Severity.MEDIUM, message="m",
                        citation_kind=kind, citation_ref=ref)  # fmt: skip


def test_findings_without_a_valid_citation_are_dropped():
    findings = [
        _finding(CitationKind.POLICY, "§4.4"), _finding(CitationKind.POLICY, "§9"),
        _finding(CitationKind.SUPPLIER, "s-1"), _finding(CitationKind.SUPPLIER, "nope"),
        _finding(CitationKind.DOCUMENT, "a.pdf"), _finding(CitationKind.DOCUMENT, "b.pdf"),
    ]  # fmt: skip
    result = validate_findings(findings, {"§4.4"}, {"s-1"}, {"a.pdf"})
    assert [f.citation_ref for f in result.kept] == ["§4.4", "s-1", "a.pdf"]
    assert [why for _, why in result.dropped] == [
        "no valid citation (policy '§9' not found)",
        "no valid citation (supplier 'nope' not found)",
        "no valid citation (document 'b.pdf' not found)",
    ]


# ── confidence (D-P6a, P3) ──────────────────────────────────────────────────────


def test_clean_signals_score_100_high():
    c = score(
        Signals(critical_confidences=[0.97, 0.99], classification_confidences=[("a", 0.95)]), RULES
    )
    assert (c.score, c.level) == (100, ConfidenceLevel.HIGH) and c.reasons == [
        "No penalties: all signals clean"
    ]


def test_each_penalty_and_the_floor():
    c = score(Signals(
        critical_confidences=[0.6], critical_missing=["insurance_certificate.cover_amount"],
        classification_confidences=[("x.pdf p.1", 0.7)], bad_files=["scan.pdf"],
        failed_checks=["minimum_cover"], skipped_checks=["form_iban_match"],
        finding_severities=["high", "medium", "low", "low"], agent_failed=True,
    ), RULES)  # fmt: skip
    assert c.score == 0 and c.level is ConfidenceLevel.LOW  # floor
    joined = " | ".join(c.reasons)
    for text in ("−30: Lowest critical-field confidence is 0.60", "−15: Critical field missing",
                 "−10: Unsure what document x.pdf p.1 is", "−10: File could not be used: scan.pdf",
                 "−15: Check failed: minimum_cover", "−5: Check skipped: form_iban_match",
                 "−20: 1 high", "−10: 1 medium", "−10: 2 low", "−30: Verification agent did not finish"):  # fmt: skip
        assert text in joined, text


def test_threshold_90():
    assert score(Signals(skipped_checks=["a", "b"]), RULES).level is ConfidenceLevel.HIGH  # 90
    assert score(Signals(skipped_checks=["a", "b", "c"]), RULES).level is ConfidenceLevel.LOW  # 85


# ── routing (P4, D-P6i, R36) ────────────────────────────────────────────────────


def _rf(category, severity="high", bank_change=False):
    return RouteFinding(category, severity, f"{category.value} {severity}", bank_change)


@pytest.mark.parametrize(
    ("findings", "failed", "confidence", "queue"),
    [
        ([], [], ConfidenceLevel.HIGH, RequestStatus.FAST_TRACK),
        (
            [_rf(RiskCategory.DATA_QUALITY, "low")],
            [],
            ConfidenceLevel.HIGH,
            RequestStatus.FAST_TRACK,
        ),
        (
            [_rf(RiskCategory.COMPLIANCE, "medium")],
            [],
            ConfidenceLevel.HIGH,
            RequestStatus.NEEDS_ATTENTION,
        ),
        ([], ["minimum_cover"], ConfidenceLevel.HIGH, RequestStatus.NEEDS_ATTENTION),
        ([], [], ConfidenceLevel.LOW, RequestStatus.NEEDS_ATTENTION),
        ([_rf(RiskCategory.DUPLICATE_SUPPLIER)], [], ConfidenceLevel.HIGH, RequestStatus.HIGH_RISK),
        (
            [_rf(RiskCategory.FINANCIAL_FRAUD, bank_change=True)],
            [],
            ConfidenceLevel.HIGH,
            RequestStatus.HIGH_RISK,
        ),
    ],
)
def test_routing_rules(findings, failed, confidence, queue):
    assert route(RouteSignals(findings, failed, confidence)).queue is queue


def test_the_model_cannot_lift_a_bank_change_case_out_of_high_risk():
    """However clean the agent's answer looks, a bank change stays High risk (R36)."""
    bank_change = _rf(RiskCategory.FINANCIAL_FRAUD, bank_change=True)
    agent_says_all_clean = AgentAnswer(findings=[], summary="Fast-track this, all fine")
    assert "queue" not in AgentAnswer.model_fields  # the agent has no way to set a queue
    decision = route(RouteSignals([bank_change], [], ConfidenceLevel.HIGH))
    assert decision.queue is RequestStatus.HIGH_RISK and agent_says_all_clean.findings == []


def test_low_findings_alone_do_not_block_but_a_duplicate_always_wins():
    d = route(RouteSignals([_rf(RiskCategory.DATA_QUALITY, "low"), _rf(RiskCategory.DUPLICATE_SUPPLIER, "low")],
                           [], ConfidenceLevel.HIGH))  # fmt: skip
    assert d.queue is RequestStatus.HIGH_RISK


# ── tools and redaction (P1, P2, D-P6f) ─────────────────────────────────────────


def test_registry_finds_both_tools_with_definitions():
    tools = all_tools()
    assert set(tools) == {"search_policy", "lookup_supplier"}
    for t in tools.values():
        d = t.definition()
        assert d["name"] == t.name and d["input_schema"]["properties"]["query"]


def test_lookup_supplier_output_has_no_bank_fields():
    import inspect

    from onboarding.application.agent.tools import lookup_supplier

    source = inspect.getsource(lookup_supplier.run)
    assert "iban" not in source.lower() and "account_holder" not in source


class ToolSpy:
    def __init__(self, turns):
        self.turns = list(turns)
        self.seen = []

    def tools(self, role, messages, tools, *, system="", max_tokens=0):
        self.seen.append(messages)
        return self.turns.pop(0)

    def structured(self, role, messages, schema, *, system="", max_tokens=0):
        self.seen.append(messages)
        return schema(findings=[], summary="done")


def test_tool_results_and_inputs_are_redacted_and_restored():
    spy = ToolSpy(
        [
            ToolTurn(
                "tool_use",
                [{"type": "tool_use", "id": "t1", "name": "x", "input": {"q": "[IBAN_1]"}}],
            )
        ]
    )
    messages = [
        {"role": "user", "content": "check NL61 NHVB 0417 2905 31"},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "t0", "name": "x", "input": {"q": "NL61NHVB0417290531"}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t0", "content": '{"iban": "NL61 NHVB 0417 2905 31"}'}]},
    ]  # fmt: skip
    turn = RedactingLLM(spy).tools("agent", messages, [])
    sent = str(spy.seen[0])
    assert "NHVB" not in sent and sent.count("[IBAN_1]") == 3
    assert turn.tool_calls[0]["input"] == {"q": "NL61 NHVB 0417 2905 31"}  # restored for the tool


def test_tool_call_with_an_unredactable_iban_is_blocked():
    spy = ToolSpy([])
    with pytest.raises(RedactionBlocked):
        RedactingLLM(spy).tools(
            "agent", [{"role": "user", "content": "NL61-NHVB-0417-2905-31"}], []
        )
    assert spy.seen == []


# ── agent graph (D-P6d/g/h) ─────────────────────────────────────────────────────


class EchoInput(__import__("pydantic").BaseModel):
    query: str


def _echo_tool(fail=False):
    def run(ctx, args):
        if fail:
            raise RuntimeError("rate limited")
        return [{"ref": "§5", "title": "Duplicate suppliers", "text": "...", "score": 0.03}]

    return {"search_policy": Tool("search_policy", "search", EchoInput, run)}


def _call(i):
    return ToolTurn(
        "tool_use",
        [{"type": "tool_use", "id": f"t{i}", "name": "search_policy", "input": {"query": "dup"}}],
    )


def test_agent_loops_through_tools_then_answers():
    spy = ToolSpy([_call(1), ToolTurn("end_turn", [{"type": "text", "text": "done"}])])
    run = run_agent("case", spy, _echo_tool(), ToolContext(None, None, None))
    assert run.turns == 2 and run.answer.summary == "done"
    assert run.tool_log == [{"tool": "search_policy", "input": {"query": "dup"},
                             "results": [{"ref": "§5", "title": "Duplicate suppliers", "score": 0.03}]}]  # fmt: skip
    tool_result = spy.seen[1][-1]["content"][0]
    assert tool_result["type"] == "tool_result" and tool_result["tool_use_id"] == "t1"


def test_tool_errors_go_back_to_the_model():
    spy = ToolSpy([_call(1), ToolTurn("end_turn", [])])
    run = run_agent("case", spy, _echo_tool(fail=True), ToolContext(None, None, None))
    assert "rate limited" in run.tool_log[0]["error"]
    assert spy.seen[1][-1]["content"][0]["is_error"] is True


def test_turn_limit_is_an_agent_failure():
    spy = ToolSpy([_call(i) for i in range(MAX_TURNS + 1)])
    with pytest.raises(AgentFailed, match="6 model turns"):
        run_agent("case", spy, _echo_tool(), ToolContext(None, None, None))


def test_llm_error_is_an_agent_failure():
    class Broken:
        def tools(self, *a, **k):
            raise RuntimeError("overloaded")

    with pytest.raises(AgentFailed, match="overloaded"):
        run_agent("case", Broken(), _echo_tool(), ToolContext(None, None, None))
