"""Insurance checks: validity today + 30 days (§4.1, R24), minimum cover for the category
(§4.2, R24), insured name = company name (§4.2)."""

from datetime import date, timedelta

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
from onboarding.domain.rules.verification.names import names_match


def _money(amount: float, currency: str) -> str:
    return f"{currency} {amount:,.0f}"


def insurance_validity(case: CaseValues, rules: PolicyRules) -> list[CheckRow]:
    name = "insurance_validity"
    certs = case.of(DocType.INSURANCE_CERTIFICATE)
    if not certs:
        return [skipped(name, "No insurance certificate")]
    needed_until = case.today + timedelta(days=rules.insurance_valid_days_ahead)
    rows = []
    for doc in certs:
        start, end = doc.get("valid_from"), doc.get("valid_until")
        if not start or not end:
            rows.append(skipped(name, f"{doc.label}: validity dates missing or unreadable"))
            continue
        start, end = date.fromisoformat(start), date.fromisoformat(end)
        detail = (
            f"{doc.label}: valid {start} to {end}; checked {case.today}, needs ≥ {needed_until}"
        )
        if start <= case.today and end >= needed_until:
            rows.append(passed(name, detail))
        else:
            why = "not yet valid" if start > case.today else (
                "expired" if end < case.today else f"expires within {rules.insurance_valid_days_ahead} days"
            )  # fmt: skip
            rows.append(failed(name, detail, FindingDraft(
                RiskCategory.COMPLIANCE, Severity.HIGH,
                f"Insurance certificate {why} (valid {start} to {end}; Policy §4.1 needs valid "
                f"today and {rules.insurance_valid_days_ahead} days ahead)", "§4.1",
            )))  # fmt: skip
    return rows


def minimum_cover(case: CaseValues, rules: PolicyRules) -> list[CheckRow]:
    name = "minimum_cover"
    certs = case.of(DocType.INSURANCE_CERTIFICATE)
    if not certs:
        return [skipped(name, "No insurance certificate")]
    if case.category is None:
        return [skipped(name, "Supplier category unknown, minimum cannot be chosen (B34)")]
    minimum = rules.cover_for(case.category)
    rows = []
    for doc in certs:
        cover = doc.get("cover_amount")
        if not cover:
            rows.append(skipped(name, f"{doc.label}: cover amount missing or unreadable"))
        elif cover["currency"] != rules.currency:
            rows.append(skipped(
                name, f"{doc.label}: cover in {cover['currency']}, not converted",
                FindingDraft(RiskCategory.DATA_QUALITY, Severity.LOW,
                             f"Insurance cover is in {cover['currency']}, not {rules.currency}; "
                             "not converted, check by hand (Policy §4.2)", "§4.2"),
            ))  # fmt: skip
        else:
            detail = (
                f"{doc.label}: {_money(cover['amount'], cover['currency'])}; minimum for "
                f"{case.category.value.replace('_', ' ')} is {_money(minimum, rules.currency)}"
            )
            if cover["amount"] >= minimum:
                rows.append(passed(name, detail))
            else:
                rows.append(failed(name, detail, FindingDraft(
                    RiskCategory.COMPLIANCE, Severity.HIGH,
                    f"Liability cover {_money(cover['amount'], cover['currency'])} is below the "
                    f"{_money(minimum, rules.currency)} minimum for "
                    f"{case.category.value.replace('_', ' ')} (Policy §4.2)", "§4.2",
                )))  # fmt: skip
    return rows


def insured_name_match(case: CaseValues, rules: PolicyRules) -> list[CheckRow]:
    name = "insured_name_match"
    certs = case.of(DocType.INSURANCE_CERTIFICATE)
    company = case.form.get("company_name") if case.form else None
    if not certs:
        return [skipped(name, "No insurance certificate")]
    if not company:
        return [skipped(name, "No company name from a registration form")]
    rows = []
    for doc in certs:
        insured = doc.get("insured_name")
        if not insured:
            rows.append(skipped(name, f"{doc.label}: insured name not found"))
        elif names_match(insured, company):
            rows.append(passed(name, f"{doc.label}: '{insured}' matches '{company}'"))
        else:
            rows.append(failed(name, f"{doc.label}: '{insured}' ≠ '{company}'", FindingDraft(
                RiskCategory.DATA_QUALITY, Severity.MEDIUM,
                f"Insured name '{insured}' does not match the company name '{company}' "
                "(Policy §4.2)", "§4.2",
            )))  # fmt: skip
    return rows
