"""Where things are kept in file storage (T49, P3): one key layout for raw emails, attachments
and rendered page images. Keys are safe relative paths."""

import re
import uuid
from pathlib import Path


def safe_name(filename: str) -> str:
    name = Path(filename).name or "file"
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name)[:150]


def email_key(email_id: object) -> str:
    return f"emails/{email_id}.eml"


def attachment_key(request_id: object, attachment_id: object, filename: str) -> str:
    return f"{request_id}/{attachment_id}-{safe_name(filename)}"


def page_image_key(request_id: uuid.UUID, attachment_id: uuid.UUID, page_number: int) -> str:
    return f"{request_id}/pages/{attachment_id}-p{page_number}.png"
