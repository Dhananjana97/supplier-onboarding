"""Is an email an onboarding request? Rules first, the LLM only when the rules can't tell (D-P3d).

One rule: onboarding wording (keywords from config/gate.yaml, P5) AND at least one attachment
→ onboarding. Everything else is unclear and goes to the LLM, which answers onboarding,
not_onboarding or unsure (D-P3e); unsure → flagged for the officer (B32).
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


class RuleResult(BaseModel):
    onboarding: bool  # False = unclear, ask the LLM
    reason: str


def apply_rules(
    subject: str | None, body: str | None, attachment_count: int, keywords: list[str]
) -> RuleResult:
    text = f"{subject or ''}\n{body or ''}".lower()
    found = [k for k in keywords if k.lower() in text]
    if found and attachment_count > 0:
        return RuleResult(
            onboarding=True,
            reason=f"Onboarding wording ({found[0]!r}) and {attachment_count} attachment(s)",
        )
    why = "no onboarding wording" if not found else "no attachments"
    return RuleResult(onboarding=False, reason=f"Rules unclear: {why}")


def email_status_for(answer: GateAnswer) -> EmailStatus:
    return {
        GateAnswer.ONBOARDING: EmailStatus.ONBOARDING,
        GateAnswer.NOT_ONBOARDING: EmailStatus.NOT_ONBOARDING,
        GateAnswer.UNSURE: EmailStatus.FLAGGED,
    }[answer]
