"""Neighbouring pages of the same type become one document (T35); separate files are never
merged (T36). Unknown pages form documents too, so they can be listed on the case (D-P4e)."""

from dataclasses import dataclass

from onboarding.domain.enums import DocType


@dataclass(frozen=True)
class ClassifiedPage:
    page_number: int
    doc_type: DocType
    confidence: float


@dataclass(frozen=True)
class DocumentSpan:
    doc_type: DocType
    first_page: int
    last_page: int
    confidence: float  # the lowest page confidence in the span (T37)


def group_pages(pages: list[ClassifiedPage]) -> list[DocumentSpan]:
    spans: list[DocumentSpan] = []
    for page in sorted(pages, key=lambda p: p.page_number):
        last = spans[-1] if spans else None
        if last and last.doc_type is page.doc_type and last.last_page == page.page_number - 1:
            spans[-1] = DocumentSpan(
                last.doc_type,
                last.first_page,
                page.page_number,
                min(last.confidence, page.confidence),
            )
        else:
            spans.append(
                DocumentSpan(page.doc_type, page.page_number, page.page_number, page.confidence)
            )
    return spans
