"""The deterministic checks (R22–R25, D-P5f). Adding a check = one function + one list entry."""

from collections.abc import Callable

from onboarding.domain.rules.verification.checks.bank import (
    account_holder_match,
    bank_letter_format,
    form_iban_match,
    iban_checksum,
)
from onboarding.domain.rules.verification.checks.base import CaseValues, CheckRow, PolicyRules
from onboarding.domain.rules.verification.checks.documents import mandatory_documents
from onboarding.domain.rules.verification.checks.insurance import (
    insurance_validity,
    insured_name_match,
    minimum_cover,
)

Check = Callable[[CaseValues, PolicyRules], list[CheckRow]]

CHECKS: list[Check] = [
    mandatory_documents,
    iban_checksum,
    insurance_validity,
    minimum_cover,
    account_holder_match,
    form_iban_match,
    insured_name_match,
    bank_letter_format,
]


def run_all(case: CaseValues, rules: PolicyRules) -> list[CheckRow]:
    return [row for check in CHECKS for row in check(case, rules)]
