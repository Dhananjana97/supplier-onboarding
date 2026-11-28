"""Reading .eml files into ParsedEmail (P2, D-P3g)."""

from email.message import EmailMessage
from pathlib import Path

import pytest
import yaml

from onboarding.domain.exceptions import EmlError
from onboarding.infrastructure.eml_reader import parse_eml

ROOT = Path(__file__).resolve().parents[3]


SAMPLES = ROOT / "sample_data"


ANSWERS = yaml.safe_load((SAMPLES / "answers.yaml").read_text())["cases"]


def _eml(case_id: str) -> bytes:
    return (SAMPLES / "emails" / f"{case_id}.eml").read_bytes()


def _message(**headers) -> EmailMessage:
    msg = EmailMessage()
    for k, v in {"From": "a@b.example", "To": "c@d.example", "Subject": "s", **headers}.items():
        if v is not None:
            msg[k] = v
    return msg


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
