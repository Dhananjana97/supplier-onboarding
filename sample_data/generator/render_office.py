"""XLSX registration form, CSV bank export and the unsupported .docx."""

import csv
from pathlib import Path

from docx import Document as DocxDocument
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from sample_data.generator.write_text import WrittenDocument

_FIXED_TIME = "2026-11-20T09:00:00"


def render_xlsx(doc: WrittenDocument, path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Registration"
    ws["A1"] = doc.title
    ws["A1"].font = Font(bold=True, size=14)
    row = 3
    for block in doc.blocks:
        if block.kind == "field":
            ws.cell(row, 1, block.label).fill = PatternFill("solid", fgColor="EEEEEE")
            cell = ws.cell(row, 2, block.value)
            cell.number_format = "@"  # keep values as text (leading zeros, spacing)
        else:
            ws.cell(row, 1, block.text).font = Font(bold=block.kind == "heading")
        row += 1
    ws.column_dimensions["A"].width = 38
    ws.column_dimensions["B"].width = 48
    from datetime import datetime

    wb.properties.created = wb.properties.modified = datetime.fromisoformat(_FIXED_TIME)
    wb.save(path)


def render_csv(doc: WrittenDocument, path: Path) -> None:
    """A bank-portal style export: one header row of labels, one row of values."""
    fields = [b for b in doc.blocks if b.kind == "field"]
    with path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([b.label for b in fields])
        writer.writerow([b.value for b in fields])


def render_docx(doc: WrittenDocument, path: Path) -> None:
    d = DocxDocument()
    d.add_heading(doc.title, level=1)
    for block in doc.blocks:
        if block.kind == "heading":
            d.add_heading(block.text, level=2)
        elif block.kind == "paragraph":
            d.add_paragraph(block.text)
        else:
            d.add_paragraph(f"{block.label}: {block.value}")
    from datetime import datetime

    d.core_properties.created = d.core_properties.modified = datetime.fromisoformat(_FIXED_TIME)
    d.save(path)
