"""A received email as plain values, independent of how it was read (T28)."""

import hashlib
from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class ParsedAttachment:
    filename: str
    declared_type: str  # what the email says; the real type is detected from the bytes
    data: bytes


@dataclass(frozen=True)
class ParsedEmail:
    message_id: str
    from_address: str
    from_name: str
    to_address: str | None
    subject: str | None
    body_text: str | None
    received_at: datetime | None
    attachments: list[ParsedAttachment] = field(default_factory=list)
    skipped_inline: list[str] = field(default_factory=list)  # inline images not kept (P2)


def fallback_message_id(raw: bytes) -> str:
    """Stands in for a missing Message-ID, so a repeated file is still recognised."""
    return f"sha256:{hashlib.sha256(raw).hexdigest()}"
