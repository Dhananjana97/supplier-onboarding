"""PDF → one page per PDF page (P1): Markdown via pymupdf4llm, or an image when the page has
(almost) no text layer — a scan (D-P4b, rendered at 150 DPI, D-P4c)."""

import pymupdf
import pymupdf4llm
from PIL import Image

from onboarding.domain.exceptions import ReadError
from onboarding.domain.rules.extraction.pages import SCAN_DPI, PageContent, is_scanned
from onboarding.infrastructure.readers.common import to_png


def read_pdf(data: bytes) -> list[PageContent]:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as e:
        raise ReadError(f"PDF could not be opened: {e}") from e
    with doc:
        if doc.page_count == 0:
            raise ReadError("PDF has no pages")
        pages: list[PageContent] = []
        for index in range(doc.page_count):
            try:
                page = doc[index]
                if is_scanned(page.get_text()):
                    pix = page.get_pixmap(dpi=SCAN_DPI)
                    image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                    pages.append(PageContent(index + 1, image_png=to_png(image)))
                else:
                    text = pymupdf4llm.to_markdown(
                        doc, pages=[index], show_progress=False, use_ocr=False
                    )
                    pages.append(PageContent(index + 1, markdown=text.strip()))
            except Exception as e:
                raise ReadError(f"PDF page {index + 1} could not be read: {e}") from e
    return pages
