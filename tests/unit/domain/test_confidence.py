"""Case confidence: 100 minus penalties, High at 90 (D-P6a, B26a)."""

from pathlib import Path

from onboarding.domain.enums import (
    ConfidenceLevel,
)
from onboarding.domain.rules.verification.confidence import Signals, score
from onboarding.infrastructure.kb_sources import load_confidence_rules

ROOT = Path(__file__).resolve().parents[3]


RULES = load_confidence_rules(ROOT / "config" / "confidence.yaml")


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
