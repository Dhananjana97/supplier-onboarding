"""Is an email an onboarding request? The LLM decides every email (D-P3d, T66 revised 29 Nov).

Onboarding wording (keywords from config/gate.yaml, P5) is only a hint in the LLM prompt: a
keyword can appear in mail that is not about supplier onboarding (an event registration, an HR
onboarding pack), so it never decides on its own. The LLM answers onboarding, not_onboarding or
unsure (D-P3e); unsure → flagged for the officer (B32).
"""

from enum import StrEnum

from pydantic import BaseModel, Field

from onboarding.domain.enums import EmailStatus


class GateAnswer(StrEnum):
    ONBOARDING = "onboarding"
    NOT_ONBOARDING = "not_onboarding"
    UNSURE = "unsure"


class LlmGateDecision(BaseModel):
    """Structured output of the LLM gate."""

    decision: GateAnswer
    reason: str = Field(description="One short sentence explaining the decision")


def keyword_hits(subject: str | None, body: str | None, keywords: list[str]) -> list[str]:
    """The gate keywords found in the subject or body (case-insensitive), in config order."""
    text = f"{subject or ''}\n{body or ''}".lower()
    return [k for k in keywords if k.lower() in text]


def email_status_for(answer: GateAnswer) -> EmailStatus:
    return {
        GateAnswer.ONBOARDING: EmailStatus.ONBOARDING,
        GateAnswer.NOT_ONBOARDING: EmailStatus.NOT_ONBOARDING,
        GateAnswer.UNSURE: EmailStatus.FLAGGED,
    }[answer]
