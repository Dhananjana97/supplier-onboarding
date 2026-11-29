"""Gate keyword hint and the gate answer → email status mapping (D-P3d, T66 revised 29 Nov)."""

from pathlib import Path

import pytest
import yaml

from onboarding.domain.rules.intake.gate import GateAnswer, email_status_for, keyword_hits
from onboarding.infrastructure.eml_reader import parse_eml
from onboarding.infrastructure.gate_config import load_keywords

ROOT = Path(__file__).resolve().parents[3]


SAMPLES = ROOT / "sample_data"


ANSWERS = yaml.safe_load((SAMPLES / "answers.yaml").read_text())["cases"]


KEYWORDS = load_keywords(ROOT / "config" / "gate.yaml")


def _eml(case_id: str) -> bytes:
    return (SAMPLES / "emails" / f"{case_id}.eml").read_bytes()


@pytest.mark.parametrize(
    ("subject", "body", "hits"),
    [
        ("Supplier ONBOARDING - Hollandia", "", ["onboarding"]),
        (
            "Hello",
            "Please find our registration form attached",
            ["registration form", "registration"],
        ),
        ("Your webinar registration", "Agenda attached", ["registration"]),  # LLM must still judge
        ("Grow your leads", "Book a demo", []),
        (None, None, []),
    ],
)
def test_keyword_hits_case_insensitive_in_config_order(subject, body, hits):
    assert keyword_hits(subject, body, KEYWORDS) == hits


@pytest.mark.parametrize("case_id", list(ANSWERS))
def test_keyword_hits_on_the_sample_emails(case_id):
    parsed = parse_eml(_eml(case_id))
    hits = keyword_hits(parsed.subject, parsed.body_text, KEYWORDS)
    # every onboarding sample carries onboarding wording; the sales pitch (case 4) has none
    assert bool(hits) is (ANSWERS[case_id]["email_status"] == "onboarding")


def test_gate_answer_maps_to_email_status():
    assert email_status_for(GateAnswer.ONBOARDING) == "onboarding"
    assert email_status_for(GateAnswer.UNSURE) == "flagged"
    assert email_status_for(GateAnswer.NOT_ONBOARDING) == "not_onboarding"
