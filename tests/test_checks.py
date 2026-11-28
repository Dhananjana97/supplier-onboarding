"""Phase 5 pure pieces: policy splitter, sources, rules, IBAN checksum, names, the seven checks
(each pass / fail / skipped, and the expected outcome on every sample case), RRF merge."""

from datetime import date
from pathlib import Path

import pytest
import yaml

from onboarding.domain.enums import CheckOutcome, DocType, RiskCategory, Severity, SupplierCategory
from onboarding.domain.rules.verification.checks import CHECKS, run_all
from onboarding.domain.rules.verification.checks.base import CaseValues, DocValues, FieldValue
from onboarding.domain.rules.verification.iban import iban_checksum_valid
from onboarding.domain.rules.verification.names import names_match, normalise_name
from onboarding.domain.rules.verification.policy import split_policy
from onboarding.domain.rules.verification.retrieval import query_terms, rrf_merge
from onboarding.infrastructure.kb_sources import load_policy_rules, read_policy, read_suppliers

ROOT = Path(__file__).resolve().parents[1]
RULES = load_policy_rules(ROOT / "config" / "policy_rules.yaml")
ANSWERS = yaml.safe_load((ROOT / "sample_data/answers.yaml").read_text())["cases"]
TODAY = date(2026, 11, 28)
R, I, B = DocType.REGISTRATION_FORM, DocType.INSURANCE_CERTIFICATE, DocType.BANK_LETTER

# ── sources, rules, helpers ─────────────────────────────────────────────────────


def test_policy_splits_into_the_nine_sections():
    sections = split_policy(read_policy(ROOT / "sample_data/policy/supplier-onboarding-policy.md"))
    assert [s.ref for s in sections] == [
        "§1",
        "§2",
        "§3",
        "§4.1",
        "§4.2",
        "§4.3",
        "§4.4",
        "§5",
        "§6",
    ]
    cover = next(s for s in sections if s.ref == "§4.2")
    assert cover.title == "Minimum insurance cover" and "EUR 2,500,000" in cover.text
    assert "§4.3" not in cover.text  # sub-sections are their own chunks


def test_supplier_csv_and_rules():
    assert len(read_suppliers(ROOT / "sample_data/suppliers.csv")) == 30
    assert RULES.cover_for(SupplierCategory.ON_SITE_CONTRACTORS) == 2_500_000
    assert RULES.cover_for(SupplierCategory.IT_SERVICES) == 1_000_000
    assert RULES.insurance_valid_days_ahead == 30 and RULES.currency == "EUR"


def test_iban_checksum():
    assert iban_checksum_valid("NL61 NHVB 0417 2905 31") and iban_checksum_valid("BE42731004528154")
    assert not iban_checksum_valid("NL61NHVB0417290532") and not iban_checksum_valid("NL61")


@pytest.mark.parametrize(
    ("a", "b"),
    [("Lumen Data Systems B.V.", "LUMEN DATA SYSTEMS BV"), ("Scheldt Steel Supply BV", "Scheldt Steel Supply N.V."),
     ("Van der Molen Logistiek B.V.", "van der molen logistiek"), ("Café Noir GmbH", "Cafe Noir")],
)  # fmt: skip
def test_names_match_across_legal_forms_and_case(a, b):
    assert names_match(a, b)


def test_different_names_do_not_match():
    assert not names_match("Van der Molen Logistiek B.V.", "Vandermolen Logistics B.V.")
    assert normalise_name("B.V.") == "" and not names_match("B.V.", "B.V.")


def test_rrf_and_query_terms():
    merged = rrf_merge([["a", "b", "c"], ["b", "d"]])
    assert [m[0] for m in merged][:2] == ["b", "a"]  # in both lists beats first in one
    assert merged[0][1] == pytest.approx(1 / 62 + 1 / 61)
    assert query_terms("Minimum cover? minimum!") == ["minimum", "cover"]


# ── each check ──────────────────────────────────────────────────────────────────


def fv(value, normalised=None):
    return FieldValue(value, value if normalised is None else normalised)


def form(**overrides):
    fields = {
        "company_name": fv("Acme B.V."),
        "iban": fv("NL61 NHVB 0417 2905 31", "NL61NHVB0417290531"),
    }
    fields.update(overrides)
    return DocValues(R, "form.pdf p.1", fields)


def insurance(
    amount=2_000_000, currency="EUR", start="2026-01-01", end="2028-12-31", insured="Acme BV"
):
    cover = None if amount is None else {"amount": amount, "currency": currency}
    return DocValues(I, "ins.pdf p.1", {
        "insured_name": fv(insured), "cover_amount": FieldValue("x", cover),
        "valid_from": fv(start), "valid_until": fv(end),
    })  # fmt: skip


def bank(holder="Acme B.V.", iban="NL61NHVB0417290531", file_type="pdf"):
    return DocValues(B, "bank.pdf p.1", {"account_holder": fv(holder), "iban": fv(iban)}, file_type)


def case(*docs, category=SupplierCategory.IT_SERVICES):
    return CaseValues(category, list(docs), TODAY)


def outcomes(c: CaseValues) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    for row in run_all(c, RULES):
        result.setdefault(row.check_name, []).append(row.outcome.value)
    return result


def test_clean_case_passes_all_seven():
    out = outcomes(case(form(), insurance(), bank()))
    assert len(out) == len(CHECKS) == 8
    assert all(v == ["pass"] for k, v in out.items() if k != "iban_checksum")
    assert out["iban_checksum"] == ["pass", "pass"]  # form IBAN and bank-letter IBAN


def test_missing_documents_fail_and_dependent_checks_skip():
    rows = run_all(case(form()), RULES)
    out = {r.check_name: r for r in rows}
    md = out["mandatory_documents"]
    assert (
        md.outcome is CheckOutcome.FAIL
        and "insurance certificate, bank confirmation letter" in md.detail
    )
    assert md.finding.policy_ref == "§3" and md.finding.risk_category is RiskCategory.COMPLIANCE
    for name in (
        "insurance_validity",
        "minimum_cover",
        "account_holder_match",
        "form_iban_match",
        "insured_name_match",
    ):
        assert out[name].outcome is CheckOutcome.SKIPPED and out[name].finding is None


@pytest.mark.parametrize(
    ("ins", "expected"),
    [(insurance(end="2026-12-20"), "fail"),  # expires within 30 days
     (insurance(end="2026-11-01"), "fail"),  # expired
     (insurance(start="2027-01-01"), "fail"),  # not yet valid
     (insurance(end="2026-12-28"), "pass"),  # exactly 30 days
     (insurance(start=None), "skipped")],
)  # fmt: skip
def test_insurance_validity(ins, expected):
    rows = [
        r for r in run_all(case(form(), ins, bank()), RULES) if r.check_name == "insurance_validity"
    ]
    assert rows[0].outcome.value == expected
    if expected == "fail":
        assert rows[0].finding.policy_ref == "§4.1" and rows[0].finding.severity is Severity.HIGH


def test_minimum_cover_by_category_currency_and_unknown_category():
    on_site = case(
        form(), insurance(amount=1_000_000), bank(), category=SupplierCategory.ON_SITE_CONTRACTORS
    )
    row = next(r for r in run_all(on_site, RULES) if r.check_name == "minimum_cover")
    assert row.outcome is CheckOutcome.FAIL and "EUR 2,500,000" in row.finding.message
    assert outcomes(case(form(), insurance(amount=1_000_000), bank()))["minimum_cover"] == ["pass"]
    usd = next(
        r
        for r in run_all(case(form(), insurance(currency="USD"), bank()), RULES)
        if r.check_name == "minimum_cover"
    )
    assert usd.outcome is CheckOutcome.SKIPPED
    assert (usd.finding.risk_category, usd.finding.severity) == (
        RiskCategory.DATA_QUALITY,
        Severity.LOW,
    )
    unknown = outcomes(case(form(), insurance(), bank(), category=None))
    assert unknown["minimum_cover"] == ["skipped"]


def test_bank_checks_fail_on_mismatch_and_bad_checksum():
    rows = run_all(
        case(form(), insurance(), bank(holder="Other Company B.V.", iban="NL52GRBK0551027384")),
        RULES,
    )
    out = {
        r.check_name: r for r in rows if r.check_name in ("account_holder_match", "form_iban_match")
    }
    assert out["account_holder_match"].outcome is CheckOutcome.FAIL
    assert out["form_iban_match"].outcome is CheckOutcome.FAIL
    assert out["form_iban_match"].finding.risk_category is RiskCategory.FINANCIAL_FRAUD
    bad = [
        r
        for r in run_all(case(form(), insurance(), bank(iban="NL61NHVB0417290532")), RULES)
        if r.check_name == "iban_checksum"
    ]
    assert [r.outcome.value for r in bad] == ["pass", "fail"] and bad[
        1
    ].finding.policy_ref == "§4.3"


def test_unreadable_iban_is_skipped_not_failed():
    doc = DocValues(
        B,
        "bank.jpg p.1",
        {"account_holder": fv("Acme B.V."), "iban": FieldValue("NL61 ????", None)},
    )
    assert outcomes(case(form(), insurance(), doc))["iban_checksum"] == ["pass", "skipped"]


def test_insured_name_mismatch_is_data_quality_medium():
    row = next(
        r
        for r in run_all(case(form(), insurance(insured="Someone Else"), bank()), RULES)
        if r.check_name == "insured_name_match"
    )
    assert row.outcome is CheckOutcome.FAIL
    assert (row.finding.risk_category, row.finding.severity) == (
        RiskCategory.DATA_QUALITY,
        Severity.MEDIUM,
    )


def test_two_insurance_certificates_give_a_row_each():
    out = outcomes(case(form(), insurance(), insurance(amount=500_000), bank()))
    assert out["minimum_cover"] == ["pass", "fail"] and out["insurance_validity"] == [
        "pass",
        "pass",
    ]


# ── expected outcomes on the sample cases (from answers.yaml, no LLM) ───────────


def sample_case(case_id: str) -> CaseValues:
    docs = []
    for f in ANSWERS[case_id]["files"]:
        for d in f["documents"]:
            fields = {n: FieldValue(a["shown"], a["value"]) for n, a in d["fields"].items() if a}
            docs.append(
                DocValues(
                    DocType(d["doc_type"]), f["file"], fields, f["file"].rsplit(".", 1)[-1].lower()
                )
            )
    category = next((d.get("supplier_category") for d in docs if d.doc_type is R), None)
    return CaseValues(SupplierCategory(category) if category else None, docs, TODAY)


ALL_PASS = {n: ["pass"] for n in ("mandatory_documents", "insurance_validity", "minimum_cover",
            "account_holder_match", "form_iban_match", "insured_name_match")}  # fmt: skip

EXPECTED = {
    "01-clean-it-services": {**ALL_PASS, "iban_checksum": ["pass", "pass"], "bank_letter_format": ["pass"]},
    "02-messy-cleaning-contractor": {
        "mandatory_documents": ["fail"], "iban_checksum": ["pass"], "insurance_validity": ["pass"],
        "minimum_cover": ["fail"], "account_holder_match": ["skipped"], "form_iban_match": ["skipped"],
        "insured_name_match": ["pass"], "bank_letter_format": ["skipped"],
    },
    "03-existing-supplier-new-iban": {
        "mandatory_documents": ["fail"], "iban_checksum": ["pass", "pass"],
        "insurance_validity": ["skipped"], "minimum_cover": ["skipped"],
        "account_holder_match": ["pass"], "form_iban_match": ["pass"], "insured_name_match": ["skipped"],
        "bank_letter_format": ["pass"],
    },
    "05-bad-files": {**ALL_PASS, "iban_checksum": ["pass", "pass"], "bank_letter_format": ["pass"]},
    "06-merged-pdf": {**ALL_PASS, "iban_checksum": ["pass", "pass"], "bank_letter_format": ["fail"]},  # B43
}  # fmt: skip


@pytest.mark.parametrize("case_id", list(EXPECTED))
def test_expected_outcomes_on_each_sample_case(case_id):
    assert outcomes(sample_case(case_id)) == EXPECTED[case_id]


def test_case_2_findings_cite_the_policy():
    findings = [
        r.finding for r in run_all(sample_case("02-messy-cleaning-contractor"), RULES) if r.finding
    ]
    assert {(f.policy_ref, f.risk_category) for f in findings} == {
        ("§3", RiskCategory.COMPLIANCE), ("§4.2", RiskCategory.COMPLIANCE),
    }  # fmt: skip
    assert any("EUR 1,000,000 is below the EUR 2,500,000 minimum" in f.message for f in findings)


def test_bank_letter_from_an_export_fails_b43():
    rows = [
        r
        for r in run_all(case(form(), insurance(), bank(file_type="csv")), RULES)
        if r.check_name == "bank_letter_format"
    ]
    assert rows[0].outcome is CheckOutcome.FAIL and rows[0].finding.policy_ref == "§3"
    assert (rows[0].finding.risk_category, rows[0].finding.severity) == (
        RiskCategory.COMPLIANCE,
        Severity.MEDIUM,
    )
    assert outcomes(case(form(), insurance(), bank(file_type="jpg")))["bank_letter_format"] == [
        "pass"
    ]
