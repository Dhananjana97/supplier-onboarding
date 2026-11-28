"""Phase 3 pure pieces: .eml reader, file-type detection, gate rules, storage, watcher."""

import os
from email.message import EmailMessage
from pathlib import Path

import pytest
import yaml

from onboarding.domain.exceptions import EmlError
from onboarding.domain.rules.intake.file_type import FileType, detect_type
from onboarding.domain.rules.intake.gate import GateAnswer, apply_rules, email_status_for
from onboarding.domain.rules.intake.storage_keys import attachment_key, email_key
from onboarding.infrastructure.eml_reader import parse_eml
from onboarding.infrastructure.gate_config import load_keywords
from onboarding.infrastructure.storage import LocalStorage
from onboarding.presentation.intake.watcher import StableFiles

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "sample_data"
ANSWERS = yaml.safe_load((SAMPLES / "answers.yaml").read_text())["cases"]
KEYWORDS = load_keywords(ROOT / "config" / "gate.yaml")


def _eml(case_id: str) -> bytes:
    return (SAMPLES / "emails" / f"{case_id}.eml").read_bytes()


# ── .eml reader ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("case_id", list(ANSWERS))
def test_reads_every_sample_email(case_id):
    parsed = parse_eml(_eml(case_id))
    assert parsed.message_id == ANSWERS[case_id]["message_id"]
    assert [a.filename for a in parsed.attachments] == [
        f["file"] for f in ANSWERS[case_id]["files"]
    ]
    assert parsed.from_address and "@" in parsed.from_address
    assert parsed.to_address == "suppliers@kestrel.example"
    assert parsed.body_text and parsed.received_at is not None
    assert all(a.data for a in parsed.attachments)


def _message(**headers) -> EmailMessage:
    msg = EmailMessage()
    for k, v in {"From": "a@b.example", "To": "c@d.example", "Subject": "s", **headers}.items():
        if v is not None:
            msg[k] = v
    return msg


def test_inline_images_are_skipped_but_real_attachments_kept():
    msg = _message(**{"Message-ID": "<x@y>"})
    msg.set_content("Hello")
    msg.add_alternative("<p>Hello <img src='cid:logo'></p>", subtype="html")
    msg.get_payload()[1].add_related(b"\x89PNG\r\n\x1a\nlogo", "image", "png", cid="<logo>")
    msg.add_attachment(b"%PDF-1.4 doc", maintype="application", subtype="pdf", filename="a.pdf")
    parsed = parse_eml(msg.as_bytes())
    assert [a.filename for a in parsed.attachments] == ["a.pdf"]
    assert parsed.skipped_inline == ["<logo>"]
    assert parsed.body_text.strip() == "Hello"


def test_missing_message_id_gets_a_hash_and_missing_body_is_none():
    msg = _message()
    msg.add_attachment(b"x", maintype="application", subtype="pdf", filename="a.pdf")
    parsed = parse_eml(msg.as_bytes())
    assert parsed.message_id.startswith("sha256:")
    assert parsed.body_text is None


@pytest.mark.parametrize(
    "raw", [b"", b"   \n", b"\x00\x01\x02 not an email", b"Subject: hi\n\nno sender"]
)
def test_unreadable_files_raise(raw):
    with pytest.raises(EmlError):
        parse_eml(raw)


# ── file type from bytes ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("case_id", "filename", "expected"),
    [
        ("01-clean-it-services", "Lumen_registration_form.xlsx", FileType.XLSX),
        ("01-clean-it-services", "Lumen_insurance_certificate.pdf", FileType.PDF),
        ("02-messy-cleaning-contractor", "IMG_20261122_insurance.png", FileType.PNG),
        ("02-messy-cleaning-contractor", "scan_registration.pdf", FileType.PDF),
        ("03-existing-supplier-new-iban", "bank_letter.jpg", FileType.JPG),
        ("05-bad-files", "company_profile.docx", FileType.DOCX),
        ("05-bad-files", "scan_0042.pdf", FileType.PDF),  # corrupt, but the bytes say PDF
        ("06-merged-pdf", "bank_details_export.csv", FileType.CSV),
    ],
)
def test_detects_each_sample_format(case_id, filename, expected):
    data = (SAMPLES / "cases" / case_id / filename).read_bytes()
    assert detect_type(data, filename) is expected


def test_bytes_win_over_the_name():
    png = (SAMPLES / "cases/02-messy-cleaning-contractor/IMG_20261122_insurance.png").read_bytes()
    assert detect_type(png, "invoice.pdf") is FileType.PNG


def test_csv_needs_text_and_a_csv_name():
    assert detect_type(b"a,b\n1,2\n", "data.csv") is FileType.CSV
    assert detect_type(b"a,b\n1,2\n", "data.txt") is FileType.UNKNOWN
    assert detect_type(b"\x00\x01\x02\x03", "data.csv") is FileType.UNKNOWN
    assert detect_type(b"", "empty.csv") is FileType.UNKNOWN


# ── gate rules ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("subject", "body", "attachments", "onboarding"),
    [
        ("Supplier onboarding - Hollandia", "", 3, True),
        ("Hello", "Please find our registration form attached", 1, True),
        ("Supplier onboarding", "", 0, False),  # wording but nothing attached → LLM (D-P3f)
        ("Quarterly offer", "Book a demo", 2, False),  # attachments but no wording → LLM
        ("Grow your leads", "Book a demo", 0, False),
    ],
)
def test_one_rule_wording_and_attachment(subject, body, attachments, onboarding):
    assert apply_rules(subject, body, attachments, KEYWORDS).onboarding is onboarding


@pytest.mark.parametrize("case_id", list(ANSWERS))
def test_rules_on_the_sample_emails(case_id):
    parsed = parse_eml(_eml(case_id))
    result = apply_rules(parsed.subject, parsed.body_text, len(parsed.attachments), KEYWORDS)
    # every onboarding sample is caught by the rule; case 4 goes to the LLM
    assert result.onboarding is (ANSWERS[case_id]["email_status"] == "onboarding")


def test_gate_answer_maps_to_email_status():
    assert email_status_for(GateAnswer.UNSURE) == "flagged"
    assert email_status_for(GateAnswer.NOT_ONBOARDING) == "not_onboarding"


def test_keywords_file_must_not_be_empty(tmp_path):
    (tmp_path / "gate.yaml").write_text("keywords: []\n")
    with pytest.raises(ValueError):
        load_keywords(tmp_path / "gate.yaml")


# ── storage ─────────────────────────────────────────────────────────────────────


def test_local_storage_round_trip_and_paths(tmp_path):
    storage = LocalStorage(tmp_path)
    key = storage.save(attachment_key("req", "att", "../../etc/passwd bad name.pdf"), b"data")
    assert key == "req/att-passwd_bad_name.pdf"
    assert storage.read(key) == b"data"
    assert email_key("e1") == "emails/e1.eml"
    with pytest.raises(ValueError):
        storage.save("../outside.txt", b"x")


# ── watcher ─────────────────────────────────────────────────────────────────────


def test_watcher_takes_only_eml_files_whose_size_is_stable(tmp_path):
    stable = StableFiles()
    a = tmp_path / "a.eml"
    a.write_bytes(b"one")
    (tmp_path / "notes.txt").write_bytes(b"ignored")
    assert stable.ready(tmp_path) == []  # first sight (also files present at start)
    a.write_bytes(b"one two")  # still being written
    assert stable.ready(tmp_path) == []
    assert stable.ready(tmp_path) == [a]  # unchanged across two polls
    os.remove(a)
    assert stable.ready(tmp_path) == []
