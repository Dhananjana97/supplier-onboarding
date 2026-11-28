"""Shared helpers for the readers."""

from io import BytesIO

from PIL import Image

from onboarding.domain.pages import MAX_IMAGE_EDGE


class ReadError(ValueError):
    """The file could not be read (T45: counts as done, becomes a finding)."""


def to_png(image: Image.Image) -> bytes:
    """RGB PNG with the long edge at most MAX_IMAGE_EDGE (D-P4c)."""
    image = image.convert("RGB")
    image.thumbnail((MAX_IMAGE_EDGE, MAX_IMAGE_EDGE))
    buffer = BytesIO()
    image.save(buffer, "PNG", optimize=True)
    return buffer.getvalue()


def _cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ").strip()


def markdown_table(rows: list[list[object]]) -> str:
    """Rows → Markdown table; the first row is the header. Empty rows are dropped."""
    rows = [[_cell(v) if v is not None else "" for v in r] for r in rows]
    rows = [r for r in rows if any(r)]
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    lines = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * width]
    lines += ["| " + " | ".join(r) + " |" for r in rows[1:]]
    return "\n".join(lines)
