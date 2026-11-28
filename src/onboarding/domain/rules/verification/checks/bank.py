"""Bank checks (§4.3): IBAN checksum (R23), account holder = company name (R25), form IBAN =
bank-letter IBAN."""

from onboarding.domain.enums import DocType, RiskCategory, Severity
from onboarding.domain.rules.verification.checks.base import (
    CaseValues,
    CheckRow,
    FindingDraft,
    PolicyRules,
    failed,
    passed,
    skipped,
)
from onboarding.domain.rules.verification.iban import compact_iban, iban_checksum_valid
from onboarding.domain.rules.verification.names import names_match


def iban_checksum(case: CaseValues, rules: PolicyRules) -> list[CheckRow]:
    """Every extracted IBAN (registration form and bank letters), one row each."""
    name = "iban_checksum"
    rows: list[CheckRow] = []
    for doc in case.of(DocType.REGISTRATION_FORM) + case.of(DocType.BANK_LETTER):
        raw, iban = doc.raw("iban"), doc.get("iban")
        if raw is None:
            continue
        if iban is None:
            rows.append(skipped(name, f"{doc.label}: IBAN '{raw}' could not be read as an IBAN"))
        elif iban_checksum_valid(iban):
            rows.append(passed(name, f"{doc.label}: {iban} checksum valid"))
        else:
            rows.append(failed(name, f"{doc.label}: {iban} checksum invalid", FindingDraft(
                RiskCategory.FINANCIAL_FRAUD, Severity.HIGH,
                f"IBAN {iban} on the {doc.doc_type.value.replace('_', ' ')} is not a valid IBAN "
                "(checksum fails, Policy §4.3)", "§4.3",
            )))  # fmt: skip
    return rows or [skipped(name, "No IBAN extracted")]


EXPORT_TYPES = {"csv", "xlsx"}


def bank_letter_format(case: CaseValues, rules: PolicyRules) -> list[CheckRow]:
    """B43: a bank-portal export (spreadsheet / CSV) is not a bank confirmation letter "issued
    by the supplier's bank" (§3); a letter must be a PDF or an image of one."""
    name = "bank_letter_format"
    letters = case.of(DocType.BANK_LETTER)
    if not letters:
        return [skipped(name, "No bank confirmation letter")]
    rows = []
    for doc in letters:
        if doc.file_type in EXPORT_TYPES:
            rows.append(failed(name, f"{doc.label}: a {doc.file_type.upper()} export, not a letter", FindingDraft(
                RiskCategory.COMPLIANCE, Severity.MEDIUM,
                f"Bank details came as a {doc.file_type.upper()} export, not a confirmation letter "
                "issued by the bank (Policy §3, B43)", "§3",
            )))  # fmt: skip
        else:
            rows.append(passed(name, f"{doc.label}: a letter ({doc.file_type or 'unknown type'})"))
    return rows


def _company(case: CaseValues) -> str | None:
    return case.form.get("company_name") if case.form else None


def account_holder_match(case: CaseValues, rules: PolicyRules) -> list[CheckRow]:
    name = "account_holder_match"
    letters = case.of(DocType.BANK_LETTER)
    company = _company(case)
    if not letters:
        return [skipped(name, "No bank confirmation letter")]
    if not company:
        return [skipped(name, "No company name from a registration form")]
    rows = []
    for doc in letters:
        holder = doc.get("account_holder")
        if not holder:
            rows.append(skipped(name, f"{doc.label}: account holder not found"))
        elif names_match(holder, company):
            rows.append(passed(name, f"{doc.label}: '{holder}' matches '{company}'"))
        else:
            rows.append(failed(name, f"{doc.label}: '{holder}' ≠ '{company}'", FindingDraft(
                RiskCategory.FINANCIAL_FRAUD, Severity.HIGH,
                f"Account holder '{holder}' on the bank letter does not match the company name "
                f"'{company}' (Policy §4.3)", "§4.3",
            )))  # fmt: skip
    return rows


def form_iban_match(case: CaseValues, rules: PolicyRules) -> list[CheckRow]:
    name = "form_iban_match"
    letters = case.of(DocType.BANK_LETTER)
    form_iban = case.form.get("iban") if case.form else None
    if not letters:
        return [skipped(name, "No bank confirmation letter")]
    if not form_iban:
        return [skipped(name, "No IBAN on the registration form")]
    rows = []
    for doc in letters:
        letter_iban = doc.get("iban")
        if not letter_iban:
            rows.append(skipped(name, f"{doc.label}: IBAN not found or not readable"))
        elif compact_iban(letter_iban) == compact_iban(form_iban):
            rows.append(passed(name, f"{doc.label}: same IBAN as the registration form"))
        else:
            rows.append(failed(name, f"{doc.label}: {letter_iban} ≠ form {form_iban}", FindingDraft(
                RiskCategory.FINANCIAL_FRAUD, Severity.HIGH,
                f"IBAN on the bank letter ({letter_iban}) differs from the IBAN on the registration "
                f"form ({form_iban}) (Policy §4.3)", "§4.3",
            )))  # fmt: skip
    return rows
