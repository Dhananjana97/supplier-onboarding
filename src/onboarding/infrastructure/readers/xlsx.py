"""XLSX → one Markdown page per non-empty sheet (P1)."""

from io import BytesIO

from openpyxl import load_workbook

from onboarding.domain.exceptions import ReadError
from onboarding.domain.rules.extraction.pages import PageContent
from onboarding.infrastructure.readers.common import markdown_table


def read_xlsx(data: bytes) -> list[PageContent]:
    try:
        wb = load_workbook(BytesIO(data), read_only=True, data_only=True)
    except Exception as e:
        raise ReadError(f"XLSX could not be opened: {e}") from e
    pages: list[PageContent] = []
    for ws in wb.worksheets:
        table = markdown_table([list(row) for row in ws.iter_rows(values_only=True)])
        if table:
            pages.append(PageContent(len(pages) + 1, markdown=f"## Sheet: {ws.title}\n\n{table}"))
    wb.close()
    if not pages:
        raise ReadError("XLSX has no non-empty sheet")
    return pages
