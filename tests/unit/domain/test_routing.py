"""Routing rules in code; the model cannot lift a case out of High risk (T13, D-P6i)."""

import pytest

from onboarding.domain.enums import (
    ConfidenceLevel,
    RequestStatus,
    RiskCategory,
)
from onboarding.domain.rules.verification.agent_findings import (
    AgentAnswer,
)
from onboarding.domain.rules.verification.routing import RouteFinding, RouteSignals, route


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
