"""Possible duplicates and bank-detail changes found in code (D-P6b, D-P6c)."""

from onboarding.domain.rules.verification.bank_change import find_bank_changes
from onboarding.domain.rules.verification.duplicates import (
    KnownSupplier,
    RequestIdentity,
    find_duplicates,
)

VANDERMOLEN = KnownSupplier(
    "s-1",
    "Vandermolen Logistics B.V.",
    "60318274",
    "NL853920176B01",
    "NL47GRBK0918273645",
    "active",
)


OTHER = KnownSupplier(
    "s-2", "Gelder Warehousing B.V.", "11111111", "NL811111111B01", "NL17GRBK0776811616", "active"
)


def test_case_3_matches_on_registration_and_vat_and_has_a_bank_change():
    request = RequestIdentity("Van der Molen Logistiek B.V.", "60318274", "NL853920176B01",
                              ["NL52 GRBK 0551 0273 84", "NL52GRBK0551027384"])  # fmt: skip
    matches = find_duplicates(request, [VANDERMOLEN, OTHER])
    assert [m.supplier.id for m in matches] == ["s-1"]
    assert matches[0].reasons == ["registration number 60318274", "VAT number NL853920176B01"]
    changes = find_bank_changes(matches, request.ibans)
    assert [(c.old_iban, c.new_iban) for c in changes] == [
        ("NL47GRBK0918273645", "NL52GRBK0551027384")
    ]


def test_new_supplier_has_no_match_and_same_iban_is_no_change():
    lumen = RequestIdentity(
        "Lumen Data Systems B.V.", "74120385", "NL859201734B01", ["NL61NHVB0417290531"]
    )
    assert find_duplicates(lumen, [VANDERMOLEN, OTHER]) == []
    same = RequestIdentity("Vandermolen Logistics BV", None, None, ["NL47 GRBK 0918 2736 45"])
    matches = find_duplicates(same, [VANDERMOLEN])
    assert matches[0].reasons == ["IBAN", "name 'Vandermolen Logistics B.V.'"]
    assert find_bank_changes(matches, same.ibans) == []


def test_name_only_match():
    request = RequestIdentity("GELDER WAREHOUSING BV", "99999999", None, [])
    assert [m.reasons for m in find_duplicates(request, [OTHER])] == [
        ["name 'Gelder Warehousing B.V.'"]
    ]
