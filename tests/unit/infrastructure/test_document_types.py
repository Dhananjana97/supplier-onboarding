"""The document-type YAML files and their loader (T57, D-P4a)."""

from pathlib import Path

import pytest

from onboarding.domain.enums import DocType, SupplierCategory
from onboarding.domain.rules.extraction.document_schema import FieldType
from onboarding.infrastructure.document_types import load_document_schemas

SCHEMA_DIR = Path(__file__).resolve().parents[3] / "config" / "document_types"


@pytest.fixture(scope="module")
def schemas():
    return load_document_schemas(SCHEMA_DIR)


def test_every_document_type_has_a_schema(schemas):
    assert set(schemas) == {
        DocType.REGISTRATION_FORM,
        DocType.INSURANCE_CERTIFICATE,
        DocType.BANK_LETTER,
    }


def test_field_lists_match_the_approved_d_p4a_list(schemas):
    assert schemas[DocType.REGISTRATION_FORM].field_names == [
        "company_name", "trading_name", "registration_number", "vat_number", "country",
        "registered_address", "supplier_category", "contact_name", "contact_email",
        "contact_phone", "iban", "signed_date",
    ]  # fmt: skip
    assert schemas[DocType.INSURANCE_CERTIFICATE].field_names == [
        "insured_name", "insurer_name", "policy_number", "coverage_type", "cover_amount",
        "valid_from", "valid_until",
    ]  # fmt: skip
    assert schemas[DocType.BANK_LETTER].field_names == [
        "account_holder", "iban", "bic", "bank_name", "letter_date",
    ]  # fmt: skip


def test_required_and_critical_flags_match_d_p4a(schemas):
    reg = schemas[DocType.REGISTRATION_FORM]
    assert {f.name for f in reg.required_fields} == {
        "company_name", "registration_number", "vat_number", "country", "registered_address",
        "supplier_category", "contact_name", "contact_email",
    }  # fmt: skip
    assert {f.name for f in reg.critical_fields} == {
        "company_name", "registration_number", "vat_number", "country", "supplier_category",
        "iban",
    }  # fmt: skip
    ins = schemas[DocType.INSURANCE_CERTIFICATE]
    assert {f.name for f in ins.critical_fields} == {
        "insured_name", "cover_amount", "valid_from", "valid_until",
    }  # fmt: skip
    assert len(ins.required_fields) == 7
    bank = schemas[DocType.BANK_LETTER]
    assert {f.name for f in bank.required_fields} == {
        "account_holder", "iban", "bank_name", "letter_date",
    }  # fmt: skip
    assert {f.name for f in bank.critical_fields} == {"account_holder", "iban"}


def test_category_choices_are_the_domain_categories(schemas):
    field = schemas[DocType.REGISTRATION_FORM].field("supplier_category")
    assert field.type is FieldType.CHOICE
    assert list(field.choices) == [c.value for c in SupplierCategory]


def test_loader_reports_a_missing_type(tmp_path):
    (tmp_path / "bank_letter.yaml").write_text((SCHEMA_DIR / "bank_letter.yaml").read_text())
    with pytest.raises(ValueError, match="no schema for"):
        load_document_schemas(tmp_path)


def test_loader_names_the_bad_file(tmp_path):
    for p in SCHEMA_DIR.glob("*.yaml"):
        (tmp_path / p.name).write_text(p.read_text())
    (tmp_path / "bank_letter.yaml").write_text("doc_type: bank_letter\ntitle: x\n")
    with pytest.raises(ValueError, match="bank_letter.yaml"):
        load_document_schemas(tmp_path)


def test_field_lookup_raises_for_unknown_name(schemas):
    with pytest.raises(KeyError):
        schemas[DocType.BANK_LETTER].field("nope")
