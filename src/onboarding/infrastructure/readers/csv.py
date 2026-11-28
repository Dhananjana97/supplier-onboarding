"""CSV → one Markdown page (P1)."""

import csv
import io

from onboarding.domain.exceptions import ReadError
from onboarding.domain.rules.extraction.pages import PageContent
from onboarding.infrastructure.readers.common import markdown_table


def read_csv(data: bytes) -> list[PageContent]:
    for encoding in ("utf-8-sig", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    table = markdown_table(list(csv.reader(io.StringIO(text), dialect)))
    if not table:
        raise ReadError("CSV is empty")
    return [PageContent(1, markdown=table)]
