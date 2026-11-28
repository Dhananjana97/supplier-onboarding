"""Builds each case's .eml file: headers from the facts, Claude-written body, the attachments."""

from email.message import EmailMessage
from email.utils import format_datetime, formataddr
from pathlib import Path

from sample_data.generator.facts import CaseFacts

CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".csv": "text/csv",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def build_eml(case: CaseFacts, buyer: dict[str, str], body: str, attachments_dir: Path) -> bytes:
    msg = EmailMessage()
    msg["From"] = formataddr((case.email.from_name, case.email.from_address))
    msg["To"] = formataddr((buyer["name"], buyer["inbox"]))
    msg["Subject"] = case.email.subject
    msg["Date"] = format_datetime(case.email.date)
    msg["Message-ID"] = case.email.message_id
    msg.set_content(body)
    for name in case.files():
        maintype, subtype = CONTENT_TYPES[Path(name).suffix.lower()].split("/")
        data = (attachments_dir / name).read_bytes()
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
    if msg.is_multipart():
        msg.set_boundary(f"=={case.id}==")  # fixed boundary: same bytes on every run
    return msg.as_bytes()
