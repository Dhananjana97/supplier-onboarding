"""Confidence score in code (D-P6a, P3, T23): 100 minus penalties, each penalty one reason.
High ≥ the configured threshold (90, B26a)."""

from dataclasses import dataclass, field

from onboarding.domain.enums import ConfidenceLevel


@dataclass(frozen=True)
class ConfidenceRules:
    high_threshold: int
    critical_field_target: float
    critical_field_missing: int
    classification_target: float
    low_classification: int
    bad_file: int
    failed_check: int
    skipped_check: int
    finding: dict[str, int]
    agent_failed: int


@dataclass(frozen=True)
class Signals:
    critical_confidences: list[float] = field(default_factory=list)
    critical_missing: list[str] = field(default_factory=list)
    classification_confidences: list[tuple[str, float]] = field(default_factory=list)  # doc, conf
    bad_files: list[str] = field(default_factory=list)
    failed_checks: list[str] = field(default_factory=list)
    skipped_checks: list[str] = field(default_factory=list)
    finding_severities: list[str] = field(default_factory=list)
    agent_failed: bool = False


@dataclass(frozen=True)
class Confidence:
    score: int
    level: ConfidenceLevel
    reasons: list[str]


def score(signals: Signals, rules: ConfidenceRules) -> Confidence:
    penalties: list[tuple[float, str]] = []
    if signals.critical_confidences:
        lowest = min(signals.critical_confidences)
        if lowest < rules.critical_field_target:
            penalties.append(((rules.critical_field_target - lowest) * 100,
                              f"Lowest critical-field confidence is {lowest:.2f}"))  # fmt: skip
    for name in signals.critical_missing:
        penalties.append((rules.critical_field_missing, f"Critical field missing: {name}"))
    for doc, conf in signals.classification_confidences:
        if conf < rules.classification_target:
            penalties.append(
                (rules.low_classification, f"Unsure what document {doc} is ({conf:.2f})")
            )
    for f in signals.bad_files:
        penalties.append((rules.bad_file, f"File could not be used: {f}"))
    for c in signals.failed_checks:
        penalties.append((rules.failed_check, f"Check failed: {c}"))
    for c in signals.skipped_checks:
        penalties.append((rules.skipped_check, f"Check skipped: {c}"))
    for severity in ("high", "medium", "low"):
        n = signals.finding_severities.count(severity)
        if n:
            penalties.append((rules.finding[severity] * n, f"{n} {severity}-severity finding(s)"))
    if signals.agent_failed:
        penalties.append((rules.agent_failed, "Verification agent did not finish"))

    value = max(0, round(100 - sum(p for p, _ in penalties)))
    level = ConfidenceLevel.HIGH if value >= rules.high_threshold else ConfidenceLevel.LOW
    reasons = [f"−{round(p)}: {why}" for p, why in penalties] or ["No penalties: all signals clean"]
    return Confidence(value, level, reasons)
