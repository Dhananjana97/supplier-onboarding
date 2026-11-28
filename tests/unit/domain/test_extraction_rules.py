"""Extraction rules: page grouping, normalisers, field checks and confidence caps (D-P4e–i)."""

from pathlib import Path

import pytest

from onboarding.domain.enums import (
    DocType,
)
from onboarding.domain.rules.extraction.extraction import (
    FieldAnswer,
    check_field,
    extraction_model,
    field_confidence,
)
from onboarding.domain.rules.extraction.grouping import ClassifiedPage, group_pages
from onboarding.domain.rules.extraction.normalise import (
    normalise_choice,
    normalise_country,
    normalise_date,
    normalise_iban,
    normalise_money,
)
from onboarding.infrastructure.document_types import load_document_schemas

ROOT = Path(__file__).resolve().parents[3]


SCHEMAS = load_document_schemas(ROOT / "config" / "document_types")


CATEGORIES = ("raw_materials", "logistics", "it_services", "on_site_contractors")


R, INS, B, U = (
    DocType.REGISTRATION_FORM,
    DocType.INSURANCE_CERTIFICATE,
    DocType.BANK_LETTER,
    DocType.UNKNOWN,
)


PAGE = {1: "| IBAN | NL61 NHVB 0417 2905 31 |\n| Date | 18 November 2026 |"}


def _answer(value, quote=None, confidence=0.95):
    return FieldAnswer(value=value, confidence=confidence, source_quote=quote, page_number=1)


@pytest.mark.parametrize(
    ("types", "spans"),
    [
        ([R], [(R, 1, 1)]),
        ([R, INS], [(R, 1, 1), (INS, 2, 2)]),  # merged PDF
        ([INS, INS, B], [(INS, 1, 2), (B, 3, 3)]),
        ([R, U, R], [(R, 1, 1), (U, 2, 2), (R, 3, 3)]),  # unknown in the middle splits
    ],
)
def test_grouping(types, spans):
    pages = [ClassifiedPage(i + 1, t, 0.9 - i * 0.1) for i, t in enumerate(types)]
    assert [(s.doc_type, s.first_page, s.last_page) for s in group_pages(pages)] == spans


def test_group_confidence_is_the_lowest_page():
    pages = [ClassifiedPage(1, INS, 0.9), ClassifiedPage(2, INS, 0.6)]
    assert group_pages(pages)[0].confidence == 0.6


@pytest.mark.parametrize(
    ("text", "iso"),
    [("20-11-2026", "2026-11-20"), ("21/11/2026", "2026-11-21"), ("25.11.2026", "2026-11-25"),
     ("1 January 2026", "2026-01-01"), ("2026-11-24", "2026-11-24"), ("01-03-2026", "2026-03-01"),
     ("soon", None), ("31-02-2026", None)],
)  # fmt: skip
def test_dates_are_day_first(text, iso):
    assert normalise_date(text) == iso


@pytest.mark.parametrize(
    ("text", "money"),
    [("EUR 2,000,000", {"amount": 2000000, "currency": "EUR"}),
     ("€ 1.000.000", {"amount": 1000000, "currency": "EUR"}),
     ("1.000.000,00 EUR", {"amount": 1000000, "currency": "EUR"}),
     ("EUR 1,250,000.50", {"amount": 1250000.5, "currency": "EUR"}),
     ("2,500,000", None), ("EUR lots", None)],
)  # fmt: skip
def test_money_both_styles(text, money):
    assert normalise_money(text) == money


def test_country_iban_and_choice():
    assert [normalise_country(c) for c in ("Netherlands", "NL", "nld", "Belgium", "Atlantis")] == [
        "NL", "NL", "NL", "BE", None,
    ]  # fmt: skip
    assert normalise_iban("nl61 nhvb 0417 2905 31") == "NL61NHVB0417290531"
    assert normalise_iban("NL00NHVB0417290531") == "NL00NHVB0417290531"  # checksum not checked
    assert normalise_iban("12345") is None
    assert normalise_choice("On-site contractor (cleaning)", CATEGORIES) == "on_site_contractors"
    assert normalise_choice("IT services", CATEGORIES) == "it_services"
    assert normalise_choice("Bakery", CATEGORIES) is None


def test_extraction_model_has_every_schema_field():
    for schema in SCHEMAS.values():
        model = extraction_model(schema)
        assert list(model.model_fields) == schema.field_names
    only = extraction_model(SCHEMAS[B], ["iban"])
    assert list(only.model_fields) == ["iban"]


def test_valid_field_passes_and_is_normalised():
    c = check_field(
        SCHEMAS[B].field("iban"), _answer("NL61 NHVB 0417 2905 31", "NL61 NHVB 0417 2905 31"), PAGE
    )
    assert c.problems == [] and c.normalised == "NL61NHVB0417290531" and c.quote_found is True
    assert field_confidence(c, still_invalid=False) == 0.95


def test_each_validation_failure():
    spec = SCHEMAS[B].field("letter_date")
    assert (
        "does not read as a valid date"
        in check_field(spec, _answer("someday", "someday"), PAGE).problems[0]
    )
    assert check_field(spec, _answer("18 November 2026", None), PAGE).problems == [
        "no source quote given"
    ]
    wrong_quote = check_field(spec, _answer("18 November 2026", "IBAN"), PAGE)
    assert "the source quote does not contain the value" in wrong_quote.problems
    missing = check_field(SCHEMAS[B].field("bank_name"), _answer(None), PAGE)
    assert missing.problems == ["required value not found"]
    optional = check_field(SCHEMAS[B].field("bic"), _answer(None), PAGE)
    assert optional.problems == []


def test_confidence_caps():
    spec = SCHEMAS[B].field("letter_date")
    not_in_page = check_field(spec, _answer("19 November 2026", "19 November 2026"), PAGE)
    assert not_in_page.quote_found is False and field_confidence(not_in_page, False) == 0.5
    assert field_confidence(not_in_page, still_invalid=True) == 0.3


def test_image_pages_skip_quote_checks():
    c = check_field(SCHEMAS[B].field("letter_date"), _answer("19-11-2026", None), {})
    assert c.problems == [] and c.quote_found is None
