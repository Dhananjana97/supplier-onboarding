"""Loading the supplier list and the policy rules files."""

from pathlib import Path

from onboarding.domain.enums import SupplierCategory
from onboarding.infrastructure.kb_sources import load_policy_rules, read_suppliers

ROOT = Path(__file__).resolve().parents[3]


RULES = load_policy_rules(ROOT / "config" / "policy_rules.yaml")


def test_supplier_csv_and_rules():
    assert len(read_suppliers(ROOT / "sample_data/suppliers.csv")) == 30
    assert RULES.cover_for(SupplierCategory.ON_SITE_CONTRACTORS) == 2_500_000
    assert RULES.cover_for(SupplierCategory.IT_SERVICES) == 1_000_000
    assert RULES.insurance_valid_days_ahead == 30 and RULES.currency == "EUR"
