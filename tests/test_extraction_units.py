"""Phase 4 pure pieces: readers, IBAN redaction, grouping, normalisers, field checks, assembly."""

from pathlib import Path

import pytest
from pydantic import BaseModel

from onboarding.domain.enums import (
    AttachmentStatus,
    DocType,
    DocumentStatus,
    RiskCategory,
    SupplierCategory,
)
from onboarding.domain.exceptions import LLMError, ReadError
from onboarding.domain.redaction import contains_iban, redact, restore
from onboarding.domain.rules.extraction.assembly import DocInfo, FileInfo, assemble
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
from onboarding.domain.rules.intake.file_type import FileType
from onboarding.infrastructure.document_types import load_document_schemas
from onboarding.infrastructure.llm.redacting import RedactingLLM, RedactionBlocked
from onboarding.infrastructure.readers import read_file

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "sample_data" / "cases"
SCHEMAS = load_document_schemas(ROOT / "config" / "document_types")
CATEGORIES = ("raw_materials", "logistics", "it_services", "on_site_contractors")


# ── readers ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("path", "file_type", "kinds"),
    [
        ("01-clean-it-services/Lumen_insurance_certificate.pdf", FileType.PDF, ["text"]),
        ("01-clean-it-services/Lumen_registration_form.xlsx", FileType.XLSX, ["text"]),
        ("02-messy-cleaning-contractor/scan_registration.pdf", FileType.PDF, ["image"]),
        ("02-messy-cleaning-contractor/IMG_20261122_insurance.png", FileType.PNG, ["image"]),
        ("03-existing-supplier-new-iban/bank_letter.jpg", FileType.JPG, ["image"]),
        ("06-merged-pdf/Scheldt_Steel_onboarding.pdf", FileType.PDF, ["text", "text"]),
        ("06-merged-pdf/bank_details_export.csv", FileType.CSV, ["text"]),
    ],
)
def test_every_format_is_read_to_pages(path, file_type, kinds):
    pages = read_file(file_type, (CASES / path).read_bytes())
    assert [("image" if p.is_image else "text") for p in pages] == kinds
    assert [p.page_number for p in pages] == list(range(1, len(kinds) + 1))


def test_text_pages_are_markdown_with_the_values():
    pdf = read_file(
        FileType.PDF, (CASES / "01-clean-it-services/Lumen_bank_confirmation.pdf").read_bytes()
    )
    assert "NL61 NHVB 0417 2905 31" in pdf[0].markdown and "|" in pdf[0].markdown
    xlsx = read_file(
        FileType.XLSX, (CASES / "01-clean-it-services/Lumen_registration_form.xlsx").read_bytes()
    )
    assert "74120385" in xlsx[0].markdown and xlsx[0].markdown.startswith("## Sheet:")


def test_images_are_resized_for_vision():
    from io import BytesIO

    from PIL import Image

    page = read_file(
        FileType.PNG,
        (CASES / "02-messy-cleaning-contractor/IMG_20261122_insurance.png").read_bytes(),
    )[0]
    with Image.open(BytesIO(page.image_png)) as img:
        assert max(img.size) <= 1568


def test_corrupt_pdf_raises():
    with pytest.raises(ReadError):
        read_file(FileType.PDF, (CASES / "05-bad-files/scan_0042.pdf").read_bytes())


# ── IBAN redaction (T72) ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "iban",
    [
        "NL61 NHVB 0417 2905 31",  # spaced
        "NL61NHVB0417290531",  # unspaced
        "nl61nhvb0417290531",  # lower case
        "NL61 NHVB 0417\n2905 31",  # wrapped over a line
        "NL61 NHVB | 0417 2905 31",  # broken by a table separator
        "NL00NHVB0417290531",  # invalid checksum — still redacted
        "BE42 7310 0452 8154",
    ],
)
def test_iban_shapes_are_redacted(iban):
    mapping: dict[str, str] = {}
    out = redact(f"Account: {iban} (main)", mapping)
    assert out == "Account: [IBAN_1] (main)" and mapping == {"[IBAN_1]": iban}


def test_other_numbers_are_left_alone():
    text = (
        "VAT NL859201734B01 · BE0712458903 · policy HL-GL-2026-118734 · KvK 74120385 · BIC NHVBNL2A"
    )
    assert redact(text, {}) == text


def test_two_ibans_get_two_placeholders_and_repeats_reuse_one():
    mapping: dict[str, str] = {}
    out = redact("A NL61NHVB0417290531 B NL52GRBK0551027384 again NL61 NHVB 0417 2905 31", mapping)
    assert out == "A [IBAN_1] B [IBAN_2] again [IBAN_1]"


def test_restore_reaches_nested_values():
    mapping = {"[IBAN_1]": "NL61 NHVB 0417 2905 31"}
    data = {"iban": {"value": "[IBAN_1]", "quote": "IBAN: [IBAN_1]"}, "list": ["x [IBAN_1]"]}
    assert restore(data, mapping) == {
        "iban": {"value": "NL61 NHVB 0417 2905 31", "quote": "IBAN: NL61 NHVB 0417 2905 31"},
        "list": ["x NL61 NHVB 0417 2905 31"],
    }


def test_fail_closed_check_finds_odd_formatting():
    assert contains_iban("NL61-NHVB-0417-2905-31")  # dashes are not redacted, but are caught
    assert not contains_iban("Thanks, see you on 2026-11-20 at 10:00")


class Echo(BaseModel):
    value: str


class SpyLLM:
    def __init__(self, reply="ok"):
        self.reply = reply
        self.seen: list = []

    def text(self, role, messages, *, system="", max_tokens=4096):
        self.seen.append((system, messages))
        return self.reply

    def structured(self, role, messages, schema, *, system="", max_tokens=16000):
        self.seen.append((system, messages))
        return schema(value=self.reply)


def test_redacting_llm_never_sends_an_iban_and_restores_the_answer():
    spy = SpyLLM(reply="IBAN is [IBAN_1]")
    llm = RedactingLLM(spy)
    image = {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/png", "data": "AAA"},
    }
    out = llm.structured(
        "extract",
        [
            {
                "role": "user",
                "content": [{"type": "text", "text": "IBAN NL61 NHVB 0417 2905 31"}, image],
            }
        ],
        Echo,
        system="Known account NL61NHVB0417290531",
    )
    # one placeholder per IBAN; restored to the first spelling seen (here: the system prompt's)
    assert out.value == "IBAN is NL61NHVB0417290531"
    system, messages = spy.seen[0]
    assert "[IBAN_1]" in system and "NHVB" not in system
    assert messages[0]["content"][0]["text"] == "IBAN [IBAN_1]"
    assert messages[0]["content"][1] == image  # images pass through (R49b gap)
    assert llm.text("gate", [{"role": "user", "content": "pay NL61 NHVB 0417 2905 31"}]) == (
        "IBAN is NL61 NHVB 0417 2905 31"
    )


def test_redacting_llm_blocks_a_call_that_still_holds_an_iban():
    spy = SpyLLM()
    with pytest.raises(RedactionBlocked) as e:
        RedactingLLM(spy).text("chat", [{"role": "user", "content": "NL61-NHVB-0417-2905-31"}])
    assert isinstance(e.value, LLMError) and spy.seen == []


# ── grouping (T35, D-P4e) ───────────────────────────────────────────────────────

R, INS, B, U = (
    DocType.REGISTRATION_FORM,
    DocType.INSURANCE_CERTIFICATE,
    DocType.BANK_LETTER,
    DocType.UNKNOWN,
)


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


# ── normalisers (D-P4i) ─────────────────────────────────────────────────────────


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


# ── extraction model, checks and confidence (P3, D-P4f/g/h) ─────────────────────


def test_extraction_model_has_every_schema_field():
    for schema in SCHEMAS.values():
        model = extraction_model(schema)
        assert list(model.model_fields) == schema.field_names
    only = extraction_model(SCHEMAS[B], ["iban"])
    assert list(only.model_fields) == ["iban"]


PAGE = {1: "| IBAN | NL61 NHVB 0417 2905 31 |\n| Date | 18 November 2026 |"}


def _answer(value, quote=None, confidence=0.95):
    return FieldAnswer(value=value, confidence=confidence, source_quote=quote, page_number=1)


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


# ── assembly (D-P4k) ────────────────────────────────────────────────────────────


def _doc(filename, doc_type, **kw):
    status = DocumentStatus.SKIPPED if doc_type is U else DocumentStatus.EXTRACTED
    return DocInfo(filename, doc_type, status, kw.pop("first", 1), kw.pop("last", 1), **kw)


def test_clean_request_has_no_findings_and_a_category():
    a = assemble(
        [
            FileInfo("r.xlsx", AttachmentStatus.EXTRACTED),
            FileInfo("i.pdf", AttachmentStatus.EXTRACTED),
        ],
        [_doc("r.xlsx", R, category="it_services"), _doc("i.pdf", INS)],
    )
    assert a.findings == [] and a.supplier_category is SupplierCategory.IT_SERVICES
    assert a.slots["registration_form"] == ["r.xlsx p.1"]


def test_every_assembly_finding_rule():
    a = assemble(
        [FileInfo("bad.pdf", AttachmentStatus.FAILED, "no pages"),
         FileInfo("p.docx", AttachmentStatus.UNSUPPORTED, "docx files are not read"),
         FileInfo("x.pdf", AttachmentStatus.EXTRACTED)],
        [_doc("x.pdf", INS, first=1, last=1, missing_required=["policy_number"]),
         _doc("x.pdf", U, first=2, last=2), _doc("x.pdf", INS, first=3, last=3)],
    )  # fmt: skip
    messages = " | ".join(f.message for f in a.findings)
    assert "bad.pdf could not be read" in messages
    assert "p.docx is not a supported type" in messages
    assert "x.pdf p.2 is not a recognised document" in messages
    assert "Required value 'policy_number' not found" in messages
    assert "More than one insurance certificate" in messages
    assert "No registration form found" in messages and a.supplier_category is None
    # missing insurance / bank letter are left to the Phase 5 check (R22)
    assert "bank" not in messages.lower()


def test_no_attachments():
    a = assemble([], [])
    assert [f.risk_category for f in a.findings] == [RiskCategory.COMPLIANCE]
    assert "no attachments" in a.findings[0].message
