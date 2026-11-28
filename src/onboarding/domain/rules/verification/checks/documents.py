"""mandatory_documents (§3, R22): all three documents, for every category (B36)."""

from onboarding.domain.enums import DocType, RiskCategory, Severity
from onboarding.domain.rules.extraction.assembly import LABEL
from onboarding.domain.rules.verification.checks.base import (
    CaseValues,
    CheckRow,
    FindingDraft,
    PolicyRules,
    failed,
    passed,
)

NAME = "mandatory_documents"
REQUIRED = (DocType.REGISTRATION_FORM, DocType.INSURANCE_CERTIFICATE, DocType.BANK_LETTER)


def mandatory_documents(case: CaseValues, rules: PolicyRules) -> list[CheckRow]:
    missing = [LABEL[t] for t in REQUIRED if not case.of(t)]
    if not missing:
        return [passed(NAME, "Registration form, insurance certificate and bank letter present")]
    text = ", ".join(missing)
    return [failed(NAME, f"Missing: {text}", FindingDraft(
        RiskCategory.COMPLIANCE, Severity.HIGH,
        f"Mandatory document missing: {text} (Policy §3)", "§3",
    ))]  # fmt: skip
