"""The gate always asks the LLM; keywords only go into the prompt as a hint (T66 revised 29 Nov)."""

from datetime import UTC, datetime

import pytest

from onboarding.application.use_cases.gate_email import decide
from onboarding.domain.enums import GateMethod
from onboarding.domain.rules.intake.email import ParsedEmail
from onboarding.domain.rules.intake.gate import GateAnswer, LlmGateDecision
from tests.fakes import FakeLLM

KEYWORDS = ["onboarding", "registration"]


def _parsed(subject: str, body: str) -> ParsedEmail:
    return ParsedEmail(
        message_id="<m1@example.nl>", from_address="anna@example.nl", from_name="Anna",
        to_address="onboarding@kestrel.nl", subject=subject, body_text=body,
        received_at=datetime(2026, 11, 29, tzinfo=UTC), attachments=[], skipped_inline=[],
    )  # fmt: skip


def _prompt(llm: FakeLLM) -> str:
    return llm.calls[0]["messages"][0]["content"]


@pytest.mark.parametrize("answer", list(GateAnswer))
def test_llm_decides_even_with_onboarding_wording(answer):
    llm = FakeLLM().queue("gate", LlmGateDecision(decision=answer, reason="why"))
    parsed = _parsed("Webinar registration confirmed", "Your onboarding webinar agenda")
    assert decide(parsed, llm, KEYWORDS) == (answer, GateMethod.LLM, "why")
    assert [c["role"] for c in llm.calls] == ["gate"]
    assert "Onboarding keywords found: 'onboarding', 'registration'" in _prompt(llm)


def test_prompt_says_none_when_no_keyword_found():
    llm = FakeLLM().queue("gate", LlmGateDecision(decision=GateAnswer.NOT_ONBOARDING, reason="r"))
    decide(_parsed("Grow your leads", "Book a demo"), llm, KEYWORDS)
    assert "Onboarding keywords found: none" in _prompt(llm)
    assert "only a\nhint" in llm.calls[0]["system"]
