"""Text PDFs (one or more documents per file, T35 case 6) and the intentionally corrupt PDF."""

import random
from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from sample_data.generator.write_text import WrittenDocument

_STYLES = getSampleStyleSheet()


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _story(doc: WrittenDocument) -> list:
    story: list = [Paragraph(_escape(doc.title), _STYLES["Title"]), Spacer(1, 4 * mm)]
    rows: list[list] = []

    def flush_rows() -> None:
        if rows:
            table = Table(rows, colWidths=[60 * mm, 105 * mm])
            table.setStyle(TableStyle([
                ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                ("BACKGROUND", (0, 0), (0, -1), colors.whitesmoke),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))  # fmt: skip
            story.extend([table, Spacer(1, 4 * mm)])
            rows.clear()

    for block in doc.blocks:
        if block.kind == "field":
            rows.append([
                Paragraph(_escape(block.label), _STYLES["BodyText"]),
                Paragraph(_escape(block.value), _STYLES["BodyText"]),
            ])  # fmt: skip
            continue
        flush_rows()
        style = _STYLES["Heading2"] if block.kind == "heading" else _STYLES["BodyText"]
        story.extend([Paragraph(_escape(block.text), style), Spacer(1, 2 * mm)])
    flush_rows()
    return story


def _build(docs: list[WrittenDocument]) -> bytes:
    buffer = BytesIO()
    story: list = []
    for i, doc in enumerate(docs):
        if i:
            story.append(PageBreak())
        story.extend(_story(doc))
    # invariant=True: no timestamps or random IDs, so re-rendering gives identical bytes
    SimpleDocTemplate(buffer, pagesize=A4, invariant=True, title=docs[0].title).build(story)
    return buffer.getvalue()


def page_count(pdf: bytes) -> int:
    import pymupdf

    with pymupdf.open(stream=pdf, filetype="pdf") as d:
        return d.page_count


def render_text_pdf(docs: list[WrittenDocument], path: Path) -> list[tuple[int, int]]:
    """Writes the PDF; returns (first_page, last_page) for each document, 1-based."""
    ranges: list[tuple[int, int]] = []
    page = 1
    for doc in docs:
        n = page_count(_build([doc]))
        ranges.append((page, page + n - 1))
        page += n
    path.write_bytes(_build(docs))
    return ranges


def render_corrupt_pdf(path: Path, seed: str) -> None:
    """A PDF header followed by noise and no cross-reference table: unreadable on purpose."""
    rng = random.Random(seed)
    noise = bytes(rng.randrange(256) for _ in range(4096))
    path.write_bytes(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<< /Type /Cat" + noise)
