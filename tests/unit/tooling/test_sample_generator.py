"""Sample-data generator (Phase 2, tasks 2–6): facts, supplier list, wording step, renderers, .eml
and answers. Uses a fake text client — no API calls."""

import csv
import email
import re
from email import policy
from pathlib import Path

import pymupdf
import pytest
from docx import Document as DocxDocument
from openpyxl import load_workbook
from PIL import Image

from onboarding.domain.enums import DocType
from onboarding.infrastructure.document_types import load_document_schemas
from sample_data.generator import render_image, render_office, render_pdf
from sample_data.generator.build_answers import build_answers
from sample_data.generator.build_eml import build_eml
from sample_data.generator.build_kb import COUNT, build_suppliers
from sample_data.generator.facts import (
    SCHEMA_DIR,
    Facts,
    check_facts,
    iban_is_valid,
    load_facts,
)
from sample_data.generator.write_text import (
    Block,
    WrittenDocument,
    WrittenEmail,
    write_document,
    write_email,
)


def read_first_page(path) -> str:
    """Opens a PDF and reads page 1; raises if it cannot (no pages counts as unreadable)."""
    with pymupdf.open(path) as d:
        if d.page_count == 0:
            raise ValueError("no pages")
        return d[0].get_text()


POLICY = Path(__file__).resolve().parents[3] / "sample_data/policy/supplier-onboarding-policy.md"


@pytest.fixture(scope="module")
def facts() -> Facts:
    return load_facts()


@pytest.fixture(scope="module")
def schemas():
    return load_document_schemas(SCHEMA_DIR)


def _written(doc) -> WrittenDocument:
    """What a well-behaved Claude would return: every value in a field block."""
    blocks = [Block(kind="paragraph", text="We confirm the following details.")]
    blocks += [Block(kind="field", label=n.replace("_", " "), value=fv.shown)
               for n, fv in doc.fields.items()]  # fmt: skip
    return WrittenDocument(title=f"{doc.doc_type.value} title", blocks=blocks)


class FakeTextClient:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts: list[str] = []

    def write(self, prompt, schema):
        self.prompts.append(prompt)
        return self.replies.pop(0)


# ── facts (task 2) ──────────────────────────────────────────────────────────────


def test_six_cases_with_the_expected_queues(facts):
    assert [(c.id[:2], c.expected.queue) for c in facts.cases] == [
        ("01", "fast_track"), ("02", "needs_attention"), ("03", "high_risk"), ("04", None),
        ("05", "needs_attention"), ("06", "needs_attention"),
    ]  # fmt: skip


def test_every_iban_in_the_facts_is_valid(facts):
    ibans = [d.fields["iban"].shown for c in facts.cases for d in c.documents if "iban" in d.fields]
    assert len(ibans) >= 8 and all(iban_is_valid(i) for i in ibans)


def test_iban_check_rejects_a_typo():
    assert iban_is_valid("NL61 NHVB 0417 2905 31")
    assert not iban_is_valid("NL61 NHVB 0417 2905 32")


def test_check_facts_reports_schema_problems(facts, schemas):
    broken = facts.model_copy(deep=True)
    doc = broken.cases[0].documents[0]
    del doc.fields["company_name"]
    doc.fields["favourite_colour"] = doc.fields["vat_number"]
    problems = check_facts(broken, schemas)
    assert any("required fields missing: ['company_name']" in p for p in problems)
    assert any("not in the schema" in p for p in problems)


def test_case_6_has_two_documents_in_one_pdf(facts):
    case = facts.case("06-merged-pdf")
    assert case.files() == ["Scheldt_Steel_onboarding.pdf", "bank_details_export.csv"]
    assert [d.doc_type for d in case.documents if d.file.endswith(".pdf")] == [
        DocType.REGISTRATION_FORM,
        DocType.INSURANCE_CERTIFICATE,
    ]


# ── policy and supplier list (task 3) ────────────────────────────────────────────


def test_policy_has_every_section_later_phases_cite():
    headings = set(re.findall(r"^#+ (§[\d.]+)", POLICY.read_text(), re.MULTILINE))
    assert {"§1", "§2", "§3", "§4.1", "§4.2", "§4.3", "§4.4", "§5", "§6"} <= headings
    text = POLICY.read_text()
    assert "EUR 2,500,000" in text and "EUR 1,000,000" in text


def test_supplier_list_has_case_3_supplier_with_old_iban_and_no_other_case_supplier(facts):
    rows = build_suppliers(facts)
    assert len(rows) == COUNT
    by_name = {r["name"]: r for r in rows}
    assert by_name["Vandermolen Logistics B.V."]["iban"] == "NL47GRBK0918273645"
    for case_id in ("01", "02", "05", "06"):
        case = next(c for c in facts.cases if c.id.startswith(case_id))
        names = {d.fields["company_name"].shown for d in case.documents
                 if "company_name" in d.fields}  # fmt: skip
        assert not names & by_name.keys()
    assert all(iban_is_valid(r["iban"]) for r in rows)
    assert len({r["name"] for r in rows}) == len(rows)


def test_supplier_list_is_deterministic(facts):
    assert build_suppliers(facts) == build_suppliers(facts)


# ── wording step (task 4) ───────────────────────────────────────────────────────


def test_missing_value_triggers_retry_then_saves(tmp_path, facts, schemas):
    case = facts.cases[0]
    doc = case.documents[2]  # bank letter
    good = _written(doc)
    bad = WrittenDocument(title="t", blocks=good.blocks[:-1])  # letter_date left out
    client = FakeTextClient(bad, good)
    out = write_document(client, case, doc, schemas[doc.doc_type], text_dir=tmp_path)
    assert out == good
    assert len(client.prompts) == 2
    assert "18 November 2026" in client.prompts[1]  # feedback names the missing value
    assert len(list(tmp_path.glob("*.json"))) == 1


def test_cached_text_is_reused_without_the_api(tmp_path, facts, schemas):
    case, doc = facts.cases[0], facts.cases[0].documents[2]
    write_document(FakeTextClient(_written(doc)), case, doc, schemas[doc.doc_type], tmp_path)
    again = write_document(None, case, doc, schemas[doc.doc_type], text_dir=tmp_path)
    assert again == _written(doc)


def test_gives_up_after_three_bad_answers(tmp_path, facts, schemas):
    case, doc = facts.cases[0], facts.cases[0].documents[2]
    bad = WrittenDocument(title="t", blocks=[])
    with pytest.raises(RuntimeError, match="still missing"):
        write_document(FakeTextClient(bad, bad, bad), case, doc, schemas[doc.doc_type], tmp_path)
    assert not list(tmp_path.glob("*.json"))


def test_no_client_and_no_cache_is_an_error(tmp_path, facts):
    with pytest.raises(RuntimeError, match="no API client"):
        write_email(None, facts.cases[0], facts.buyer, text_dir=tmp_path)


# ── renderers (task 5) ──────────────────────────────────────────────────────────


def _pdf_text(path: Path) -> str:
    with pymupdf.open(path) as d:
        return "\n".join(p.get_text() for p in d)


def test_text_pdf_contains_every_value_and_merged_pages_are_counted(tmp_path, facts):
    case = facts.case("06-merged-pdf")
    docs = [d for d in case.documents if d.file.endswith(".pdf")]
    path = tmp_path / "merged.pdf"
    ranges = render_pdf.render_text_pdf([_written(d) for d in docs], path)
    assert ranges[0][0] == 1 and ranges[1][0] == ranges[0][1] + 1
    text = " ".join(_pdf_text(path).split())
    for d in docs:
        for fv in d.fields.values():
            assert " ".join(fv.shown.split()) in text, fv.shown


def test_text_pdf_is_byte_identical_on_rerun(tmp_path, facts):
    doc = facts.cases[0].documents[1]
    a, b = tmp_path / "a.pdf", tmp_path / "b.pdf"
    render_pdf.render_text_pdf([_written(doc)], a)
    render_pdf.render_text_pdf([_written(doc)], b)
    assert a.read_bytes() == b.read_bytes()


def test_corrupt_pdf_cannot_be_opened(tmp_path):
    path = tmp_path / "bad.pdf"
    render_pdf.render_corrupt_pdf(path, seed="x")
    assert path.read_bytes().startswith(b"%PDF")
    with pytest.raises(Exception):  # noqa: B017 - any failure means unreadable
        read_first_page(path)


def test_scanned_pdf_and_photos_open_as_images(tmp_path, facts):
    doc = _written(facts.cases[1].documents[0])
    render_image.render_scanned_pdf(doc, tmp_path / "s.pdf", seed="s")
    with pymupdf.open(tmp_path / "s.pdf") as d:
        assert d.page_count == 1
        assert d[0].get_text().strip() == ""  # an image, no text layer
    for name in ("p.png", "p.jpg"):
        render_image.render_photo(doc, tmp_path / name, seed="p")
        with Image.open(tmp_path / name) as img:
            assert img.width > 1000 and img.mode == "RGB"


def test_image_effects_are_seeded(facts):
    doc = _written(facts.cases[1].documents[0])
    a = render_image.scan_effect(render_image.draw_document(doc), "seed").tobytes()
    b = render_image.scan_effect(render_image.draw_document(doc), "seed").tobytes()
    assert a == b


def test_xlsx_csv_and_docx(tmp_path, facts):
    reg = facts.cases[0].documents[0]
    render_office.render_xlsx(_written(reg), tmp_path / "r.xlsx")
    ws = load_workbook(tmp_path / "r.xlsx").active
    cells = {str(c.value) for row in ws.iter_rows() for c in row if c.value is not None}
    assert {fv.shown for fv in reg.fields.values()} <= cells

    bank = facts.case("06-merged-pdf").documents[2]
    render_office.render_csv(_written(bank), tmp_path / "b.csv")
    rows = list(csv.reader((tmp_path / "b.csv").open()))
    assert len(rows) == 2 and rows[1] == [fv.shown for fv in bank.fields.values()]

    render_office.render_docx(_written(reg), tmp_path / "p.docx")
    assert DocxDocument(tmp_path / "p.docx").paragraphs[0].text


# ── .eml and answers (task 6) ───────────────────────────────────────────────────


def test_eml_has_headers_body_and_attachments(tmp_path, facts):
    case = facts.case("03-existing-supplier-new-iban")
    for name in case.files():
        (tmp_path / name).write_bytes(b"x")
    raw = build_eml(case, facts.buyer, "Hello, please register us.", tmp_path)
    msg = email.message_from_bytes(raw, policy=policy.default)
    assert msg["Message-ID"] == case.email.message_id
    assert msg["Subject"] == case.email.subject
    assert "suppliers@kestrel.example" in msg["To"]
    assert msg.get_body(("plain",)).get_content().strip() == "Hello, please register us."
    atts = [(p.get_filename(), p.get_content_type()) for p in msg.iter_attachments()]
    assert atts == [("Registration_VanDerMolen.pdf", "application/pdf"),
                    ("bank_letter.jpg", "image/jpeg")]  # fmt: skip
    assert raw == build_eml(case, facts.buyer, "Hello, please register us.", tmp_path)


def test_eml_without_attachments(tmp_path, facts):
    raw = build_eml(facts.case("04-not-onboarding"), facts.buyer, "Buy now", tmp_path)
    msg = email.message_from_bytes(raw, policy=policy.default)
    assert not list(msg.iter_attachments())


def test_answers_cover_every_document_with_every_schema_field(facts, schemas):
    answers = build_answers(facts, schemas, {})["cases"]
    assert set(answers) == {c.id for c in facts.cases}
    case5 = answers["05-bad-files"]
    assert [f["status"] for f in case5["files"]] == ["ok", "ok", "ok", "failed", "unsupported"]
    for case in facts.cases:
        docs = [d for f in answers[case.id]["files"] for d in f["documents"]]
        assert len(docs) == len(case.documents)
        for d in docs:
            assert set(d["fields"]) == set(schemas[DocType(d["doc_type"])].field_names)
    reg1 = answers["01-clean-it-services"]["files"][0]["documents"][0]["fields"]
    assert reg1["country"] == {"shown": "Netherlands", "value": "NL"}
    reg3 = answers["03-existing-supplier-new-iban"]["files"][0]["documents"][0]["fields"]
    assert reg3["contact_phone"] is None  # optional field left out → null


def test_email_writer_saves_body(tmp_path, facts):
    out = write_email(
        FakeTextClient(WrittenEmail(body="Hi")), facts.cases[0], facts.buyer, tmp_path
    )
    assert out.body == "Hi" and len(list(tmp_path.glob("*email.json"))) == 1
