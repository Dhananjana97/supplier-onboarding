"""Phase 2 exit test, run against the committed sample data (sample_data/)."""

import csv
import email
import json
from email import policy
from pathlib import Path

import pymupdf
import pytest
import yaml
from docx import Document as DocxDocument
from openpyxl import load_workbook
from PIL import Image

from sample_data.generator.facts import load_facts


def read_first_page(path) -> str:
    """Opens a PDF and reads page 1; raises if it cannot (no pages counts as unreadable)."""
    with pymupdf.open(path) as d:
        if d.page_count == 0:
            raise ValueError("no pages")
        return d[0].get_text()


ROOT = Path(__file__).resolve().parents[1] / "sample_data"
ANSWERS = yaml.safe_load((ROOT / "answers.yaml").read_text())["cases"]
FACTS = load_facts()


def _norm(text: str) -> str:
    return " ".join(text.split())


def _file_text(path: Path) -> str | None:
    """Text of a file, or None for image-only files (scans, photos)."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        with pymupdf.open(path) as d:
            text = "\n".join(p.get_text() for p in d)
        return text if text.strip() else None
    if suffix == ".xlsx":
        ws = load_workbook(path).active
        return "\n".join(str(c.value) for row in ws.iter_rows() for c in row if c.value)
    if suffix == ".csv":
        return path.read_text()
    return None


@pytest.mark.parametrize("case", FACTS.cases, ids=lambda c: c.id)
def test_every_sample_file_opens_except_the_corrupt_one(case):
    for name in case.files():
        path = ROOT / "cases" / case.id / name
        assert path.exists(), path
        extra = next((e for e in case.extra_files if e.file == name), None)
        if extra and extra.kind == "corrupt_pdf":
            with pytest.raises(Exception):  # noqa: B017 - any failure means unreadable
                read_first_page(path)
            continue
        suffix = path.suffix.lower()
        if suffix == ".pdf":
            with pymupdf.open(path) as d:
                assert d.page_count >= 1
        elif suffix in (".png", ".jpg"):
            with Image.open(path) as img:
                img.verify()
        elif suffix == ".xlsx":
            load_workbook(path)
        elif suffix == ".csv":
            assert list(csv.reader(path.open()))
        elif suffix == ".docx":
            DocxDocument(path)


@pytest.mark.parametrize("case", FACTS.cases, ids=lambda c: c.id)
def test_every_eml_parses_with_exactly_the_expected_attachments(case):
    raw = (ROOT / "emails" / f"{case.id}.eml").read_bytes()
    msg = email.message_from_bytes(raw, policy=policy.default)
    assert msg["Message-ID"] == case.email.message_id
    assert msg.get_body(("plain",)).get_content().strip()
    attachments = {p.get_filename(): p.get_payload(decode=True) for p in msg.iter_attachments()}
    assert list(attachments) == case.files()
    for name, content in attachments.items():
        assert content == (ROOT / "cases" / case.id / name).read_bytes()


@pytest.mark.parametrize("case", FACTS.cases, ids=lambda c: c.id)
def test_every_answer_value_appears_in_its_document(case):
    text_dir = ROOT / "generator" / "text"
    for file_entry in ANSWERS[case.id]["files"]:
        path = ROOT / "cases" / case.id / file_entry["file"]
        file_text = _file_text(path)
        for doc in file_entry["documents"]:
            if file_text is None:  # scan / photo: check the text it was drawn from
                written = json.loads(
                    (text_dir / f"{case.id}__{path.stem}__{doc['doc_type']}.json").read_text()
                )["content"]
                file_text = "\n".join(
                    [written["title"]]
                    + [f"{b['label']}: {b['value']}" if b["kind"] == "field" else b["text"]
                       for b in written["blocks"]]
                )  # fmt: skip
            for name, answer in doc["fields"].items():
                if answer is not None:
                    assert _norm(answer["shown"]) in _norm(file_text), (path.name, name)


def test_answers_cover_every_document_in_every_case():
    assert set(ANSWERS) == {c.id for c in FACTS.cases}
    for case in FACTS.cases:
        docs = [d for f in ANSWERS[case.id]["files"] for d in f["documents"]]
        assert [d["doc_type"] for d in docs] == [d.doc_type.value for d in case.documents]
        assert ANSWERS[case.id]["queue"] == (case.expected.queue and case.expected.queue.value)


def test_merged_pdf_documents_are_on_separate_pages():
    pdf = ANSWERS["06-merged-pdf"]["files"][0]
    first, second = pdf["documents"]
    assert first["first_page"] == 1 and second["first_page"] == first["last_page"] + 1


def test_supplier_list_and_policy_are_present():
    rows = list(csv.DictReader((ROOT / "suppliers.csv").open()))
    assert len(rows) == 30
    assert (ROOT / "policy" / "supplier-onboarding-policy.md").read_text().startswith("# Kestrel")
