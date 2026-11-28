"""Attachment downloads: which files open in the browser and a Content-Disposition header that a
sender-chosen filename cannot break.

Only PDF and PNG/JPEG images open in the browser (the content type is detected from the bytes at
intake, so a renamed HTML or SVG file is never served as one); everything else, and any file that
failed or is unsupported, downloads.
"""

from urllib.parse import quote

from onboarding.domain.rules.intake.storage_keys import safe_name

INLINE_TYPES = frozenset({"application/pdf", "image/png", "image/jpeg"})
_NEVER_INLINE_STATUSES = frozenset({"failed", "unsupported"})


def opens_inline(content_type: str, status: str) -> bool:
    return content_type in INLINE_TYPES and status not in _NEVER_INLINE_STATUSES


def content_disposition(filename: str, *, inline: bool) -> str:
    """An ASCII-only fallback name plus the real name percent-encoded (RFC 6266 / 5987)."""
    kind = "inline" if inline else "attachment"
    return (
        f"{kind}; filename=\"{safe_name(filename)}\"; filename*=UTF-8''{quote(filename, safe='')}"
    )
