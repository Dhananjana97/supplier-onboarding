"""What every check takes and returns (P1). Checks are pure: plain values in, results out."""

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from onboarding.domain.enums import CheckOutcome, DocType, RiskCategory, Severity, SupplierCategory


@dataclass(frozen=True)
class PolicyRules:
    currency: str
    minimum_cover: dict[str, int]  # category value → amount; "default" for the rest
    insurance_valid_days_ahead: int

    def cover_for(self, category: SupplierCategory) -> int:
        return self.minimum_cover.get(category.value, self.minimum_cover["default"])


@dataclass(frozen=True)
class FieldValue:
    value: str | None  # as extracted
    normalised: Any  # None when missing or invalid after the retry


@dataclass(frozen=True)
class DocValues:
    doc_type: DocType
    label: str  # e.g. "Lumen_bank_confirmation.pdf p.1" — shown in details
    fields: dict[str, FieldValue] = field(default_factory=dict)
    file_type: str | None = None  # detected type of the file it came from (pdf, png, csv, …)

    def get(self, name: str) -> Any:
        f = self.fields.get(name)
        return f.normalised if f else None

    def raw(self, name: str) -> str | None:
        f = self.fields.get(name)
        return f.value if f else None


@dataclass(frozen=True)
class CaseValues:
    category: SupplierCategory | None
    documents: list[DocValues]
    today: date

    def of(self, doc_type: DocType) -> list[DocValues]:
        return [d for d in self.documents if d.doc_type is doc_type]

    @property
    def form(self) -> DocValues | None:
        forms = self.of(DocType.REGISTRATION_FORM)
        return forms[0] if forms else None


@dataclass(frozen=True)
class FindingDraft:
    risk_category: RiskCategory
    severity: Severity
    message: str
    policy_ref: str  # e.g. "§4.2"


@dataclass(frozen=True)
class CheckRow:
    check_name: str
    outcome: CheckOutcome
    detail: str
    finding: FindingDraft | None = None


def passed(name: str, detail: str) -> CheckRow:
    return CheckRow(name, CheckOutcome.PASS, detail)


def skipped(name: str, detail: str, finding: FindingDraft | None = None) -> CheckRow:
    return CheckRow(name, CheckOutcome.SKIPPED, detail, finding)


def failed(name: str, detail: str, finding: FindingDraft) -> CheckRow:
    return CheckRow(name, CheckOutcome.FAIL, detail, finding)
