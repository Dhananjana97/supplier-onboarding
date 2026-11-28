"""Builds the existing supplier list (P2): ~30 fictional records, deterministic (fixed seed).

The case-3 supplier is included with its original IBAN; the suppliers of the other cases are not.
"""

import csv
import random
from datetime import date, timedelta
from pathlib import Path

from sample_data.generator.facts import Facts, iban_is_valid

SEED = 20261128
COUNT = 30
FIELDS = [
    "name", "registration_number", "vat_number", "country", "category", "iban",
    "account_holder", "status", "onboarded_on",
]  # fmt: skip

_FIRST = [
    "Aalster", "Brabant", "Delfts", "Eemland", "Friese", "Gelder", "Hanze", "IJssel", "Kennemer",
    "Lingewaard", "Maas", "Noorder", "Oostland", "Peel", "Rijnmond", "Schelde", "Twente",
    "Veluwe", "Waddenzee", "Zeeland", "Amstel", "Dommel", "Linge", "Vecht", "Zaan",
]  # fmt: skip
_SECOND = {
    "raw_materials": ["Metals", "Polymers", "Alloys", "Timber", "Packaging", "Castings"],
    "logistics": ["Transport", "Freight", "Logistics", "Warehousing", "Couriers"],
    "it_services": ["Software", "IT Solutions", "Cloud Services", "Systems", "Networks"],
    "on_site_contractors": ["Facility Services", "Maintenance", "Installations", "Cleaning"],
}
_BANKS = ["NHVB", "GRBK", "ZDBK"]  # fictional bank codes (Noordhaven, Greenbridge, Zuiderdam)


def _nl_iban(bank: str, account: int) -> str:
    bban = f"{bank}{account:010d}"
    digits = "".join(str(int(c, 36)) for c in bban + "NL00")
    return f"NL{98 - int(digits) % 97:02d}{bban}"


def build_suppliers(facts: Facts) -> list[dict[str, str]]:
    rng = random.Random(SEED)
    case_names = {
        d.fields["company_name"].shown
        for c in facts.cases
        for d in c.documents
        if "company_name" in d.fields
    }
    categories = list(_SECOND)
    rows: list[dict[str, str]] = []
    used_names: set[str] = set()
    firsts = _FIRST[:]
    rng.shuffle(firsts)
    for i in range(COUNT - 1):
        category = categories[i % len(categories)]
        name = f"{firsts[i % len(firsts)]} {rng.choice(_SECOND[category])} B.V."
        if name in used_names or name in case_names:
            continue
        used_names.add(name)
        reg = f"{rng.randint(10_000_000, 99_999_999)}"
        rows.append({
            "name": name,
            "registration_number": reg,
            "vat_number": f"NL{rng.randint(800_000_000, 899_999_999)}B01",
            "country": "NL",
            "category": category,
            "iban": _nl_iban(rng.choice(_BANKS), rng.randint(100_000_000, 999_999_999)),
            "account_holder": name,
            "status": "inactive" if i % 11 == 10 else "active",
            "onboarded_on": (date(2018, 1, 1) + timedelta(days=rng.randint(0, 2900))).isoformat(),
        })  # fmt: skip
    for case in facts.cases:
        if case.existing_supplier:
            s = case.existing_supplier
            rows.append({**{k: s[k] for k in FIELDS if k in s}, "status": "active"})
    rows.sort(key=lambda r: r["name"])
    assert all(iban_is_valid(r["iban"]) for r in rows)
    return rows


def write_suppliers(rows: list[dict[str, str]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
