"""Reads a raw .eml file into a ParsedEmail (stdlib `email`). Inline images are skipped (P2)."""

import hashlib
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime

from onboarding.domain.email import ParsedAttachment, ParsedEmail


class EmlError(ValueError):
    """The file is not a readable email (D-P3g)."""


def fallback_message_id(raw: bytes) -> str:
    return f"sha256:{hashlib.sha256(raw).hexdigest()}"


def _is_inline_image(part: EmailMessage) -> bool:
    if part.get_content_maintype() != "image":
        return False
    return part.get_content_disposition() == "inline" or part.get("Content-ID") is not None


def parse_eml(raw: bytes) -> ParsedEmail:
    if not raw.strip():
        raise EmlError("empty file")
    try:
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        from_header = str(msg.get("From") or "")
    except Exception as e:
        raise EmlError(f"cannot parse email: {e}") from e
    if msg.defects and not from_header:
        raise EmlError(f"not an email: {msg.defects[0].__class__.__name__}")
    addresses = getaddresses([from_header])
    if not addresses or not addresses[0][1] or "@" not in addresses[0][1]:
        raise EmlError("no sender address (From header missing or invalid)")
    from_name, from_address = addresses[0]
    to = getaddresses([str(msg.get("To") or "")])

    received_at = None
    if msg.get("Date"):
        try:
            received_at = parsedate_to_datetime(str(msg["Date"]))
        except (TypeError, ValueError):
            received_at = None

    body = msg.get_body(preferencelist=("plain", "html"))
    body_text = body.get_content() if body is not None else None

    attachments: list[ParsedAttachment] = []
    skipped: list[str] = []
    for part in msg.walk():
        if part.is_multipart() or part is body:
            continue
        filename = part.get_filename()
        if _is_inline_image(part):
            skipped.append(filename or part.get("Content-ID", "inline image"))
            continue
        if part.get_content_disposition() != "attachment" and not filename:
            continue  # alternative bodies etc.
        data = part.get_payload(decode=True) or b""
        attachments.append(
            ParsedAttachment(
                filename=filename or "attachment",
                declared_type=part.get_content_type(),
                data=data,
            )
        )

    return ParsedEmail(
        message_id=str(msg.get("Message-ID") or "").strip() or fallback_message_id(raw),
        from_address=from_address,
        from_name=from_name,
        to_address=to[0][1] if to and to[0][1] else None,
        subject=str(msg["Subject"]) if msg.get("Subject") else None,
        body_text=body_text,
        received_at=received_at,
        attachments=attachments,
        skipped_inline=skipped,
    )
