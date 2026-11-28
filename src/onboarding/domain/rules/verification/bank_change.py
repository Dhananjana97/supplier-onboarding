"""Bank-detail change (D-P6c, code only): the request matches an existing supplier and an
extracted IBAN differs from the IBAN on record."""

from dataclasses import dataclass

from onboarding.domain.rules.verification.duplicates import SupplierMatch
from onboarding.domain.rules.verification.iban import compact_iban


@dataclass(frozen=True)
class BankChange:
    match: SupplierMatch
    new_iban: str
    old_iban: str


def find_bank_changes(matches: list[SupplierMatch], extracted_ibans: list[str]) -> list[BankChange]:
    new = {compact_iban(i) for i in extracted_ibans if i}
    changes = []
    for m in matches:
        if not m.supplier.iban:
            continue
        old = compact_iban(m.supplier.iban)
        for iban in sorted(new - {old}):
            changes.append(BankChange(m, iban, old))
    return changes
