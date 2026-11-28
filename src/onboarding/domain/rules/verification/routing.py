"""Routing rules in code (P4, R36, T13). The agent only contributes findings; it has no queue
field, so it can never take a case out of High risk or put one into Fast-track."""

from dataclasses import dataclass

from onboarding.domain.enums import ConfidenceLevel, RequestStatus, RiskCategory


@dataclass(frozen=True)
class RouteFinding:
    risk_category: RiskCategory
    severity: str
    message: str
    bank_change: bool = False


@dataclass(frozen=True)
class RouteSignals:
    findings: list[RouteFinding]
    failed_checks: list[str]
    confidence: ConfidenceLevel


@dataclass(frozen=True)
class Route:
    queue: RequestStatus
    reasons: list[str]


def route(signals: RouteSignals) -> Route:
    high_risk = [
        f.message
        for f in signals.findings
        if f.bank_change or f.risk_category is RiskCategory.DUPLICATE_SUPPLIER
    ]
    if high_risk:  # rule 1 (R36): whatever the agent says
        return Route(RequestStatus.HIGH_RISK, high_risk)
    reasons = [f.message for f in signals.findings if f.severity in ("high", "medium")]
    reasons += [f"Check failed: {c}" for c in signals.failed_checks]
    if signals.confidence is ConfidenceLevel.LOW:
        reasons.append("Confidence is low")
    if reasons:  # rule 2 (D-P6i)
        return Route(RequestStatus.NEEDS_ATTENTION, reasons)
    return Route(
        RequestStatus.FAST_TRACK,
        ["Verified – awaiting sign-off: no blocking findings, high confidence"],
    )
