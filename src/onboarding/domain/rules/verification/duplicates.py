"""Possible duplicate suppliers, found in code (D-P6b code part): exact registration number, VAT
number or IBAN match against the supplier table, or an equal normalised name (D-P5h)."""

import re
from dataclasses import dataclass

from onboarding.domain.rules.verification.iban import compact_iban
from onboarding.domain.rules.verification.names import names_match


@dataclass(frozen=True)
class KnownSupplier:
    id: str
    name: str
    registration_number: str | None
    vat_number: str | None
    iban: str | None
    status: str


@dataclass(frozen=True)
class RequestIdentity:
    company_name: str | None
    registration_number: str | None
    vat_number: str | None
    ibans: list[str]


@dataclass(frozen=True)
class SupplierMatch:
    supplier: KnownSupplier
    reasons: list[str]  # e.g. ["registration number 60318274", "VAT number NL853920176B01"]


def _id(value: str | None) -> str:
    return re.sub(r"[\s.\-]", "", value or "").upper()


def find_duplicates(
    request: RequestIdentity, suppliers: list[KnownSupplier]
) -> list[SupplierMatch]:
    ibans = {compact_iban(i) for i in request.ibans if i}
    matches = []
    for s in suppliers:
        reasons = []
        if _id(request.registration_number) and _id(request.registration_number) == _id(
            s.registration_number
        ):
            reasons.append(f"registration number {s.registration_number}")
        if _id(request.vat_number) and _id(request.vat_number) == _id(s.vat_number):
            reasons.append(f"VAT number {s.vat_number}")
        if s.iban and compact_iban(s.iban) in ibans:
            reasons.append("IBAN")
        if request.company_name and names_match(request.company_name, s.name):
            reasons.append(f"name '{s.name}'")
        if reasons:
            matches.append(SupplierMatch(s, reasons))
    return matches
