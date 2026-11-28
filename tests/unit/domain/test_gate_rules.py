"""Gate keyword rules and the gate answer → email status mapping (D-P3d)."""

from pathlib import Path

import pytest
import yaml

from onboarding.domain.rules.intake.gate import GateAnswer, apply_rules, email_status_for
from onboarding.infrastructure.eml_reader import parse_eml
from onboarding.infrastructure.gate_config import load_keywords

ROOT = Path(__file__).resolve().parents[3]


SAMPLES = ROOT / "sample_data"


ANSWERS = yaml.safe_load((SAMPLES / "answers.yaml").read_text())["cases"]


KEYWORDS = load_keywords(ROOT / "config" / "gate.yaml")


def _eml(case_id: str) -> bytes:
    return (SAMPLES / "emails" / f"{case_id}.eml").read_bytes()


@pytest.mark.parametrize(
    ("subject", "body", "attachments", "onboarding"),
    [
        ("Supplier onboarding - Hollandia", "", 3, True),
        ("Hello", "Please find our registration form attached", 1, True),
        ("Supplier onboarding", "", 0, False),  # wording but nothing attached → LLM (D-P3f)
        ("Quarterly offer", "Book a demo", 2, False),  # attachments but no wording → LLM
        ("Grow your leads", "Book a demo", 0, False),
    ],
)
def test_one_rule_wording_and_attachment(subject, body, attachments, onboarding):
    assert apply_rules(subject, body, attachments, KEYWORDS).onboarding is onboarding


@pytest.mark.parametrize("case_id", list(ANSWERS))
def test_rules_on_the_sample_emails(case_id):
    parsed = parse_eml(_eml(case_id))
    result = apply_rules(parsed.subject, parsed.body_text, len(parsed.attachments), KEYWORDS)
    # every onboarding sample is caught by the rule; case 4 goes to the LLM
    assert result.onboarding is (ANSWERS[case_id]["email_status"] == "onboarding")


def test_gate_answer_maps_to_email_status():
    assert email_status_for(GateAnswer.UNSURE) == "flagged"
    assert email_status_for(GateAnswer.NOT_ONBOARDING) == "not_onboarding"
