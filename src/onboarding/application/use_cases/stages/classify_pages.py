"""Page classification (one Haiku call per file, a result per page, D-P4d) and grouping into
document rows (T35, D-P4e)."""

import uuid

from pydantic import BaseModel, Field

from onboarding.application.agent.prompts import prompt
from onboarding.application.steps import step
from onboarding.application.use_cases.stages.read_files import page_blocks
from onboarding.domain.entities import Document, Page
from onboarding.domain.enums import DocType, DocumentStatus
from onboarding.domain.interfaces.llm import LLM
from onboarding.domain.interfaces.storage import FileStorage
from onboarding.domain.interfaces.unit_of_work import UnitOfWork
from onboarding.domain.rules.extraction.grouping import ClassifiedPage, group_pages


class PageLabel(BaseModel):
    page_number: int
    doc_type: DocType
    confidence: float = Field(ge=0, le=1)
    reason: str


class FileClassification(BaseModel):
    pages: list[PageLabel]


def classify_pages(
    uow: UnitOfWork,
    attachment_id: uuid.UUID,
    email_id: uuid.UUID,
    pages: list[Page],
    llm: LLM,
    storage: FileStorage,
) -> list[Document]:
    attachment = uow.requests.get_attachment(attachment_id)
    with step(uow, email_id=email_id, request_id=attachment.request_id, name="classify") as detail:
        detail["file"] = attachment.filename
        intro = {"type": "text", "text": f"File: {attachment.filename} ({len(pages)} page(s))"}
        result = llm.structured(
            "classify",
            [{"role": "user", "content": [intro, *page_blocks(pages, storage)]}],
            FileClassification,
            system=prompt("classify"),
            max_tokens=2000,
        )
        labels = {label.page_number: label for label in result.pages}
        for page in pages:
            label = labels.get(page.page_number)
            page.doc_type = label.doc_type if label else DocType.UNKNOWN
            page.classification_confidence = label.confidence if label else 0.0
            page.classification_reason = label.reason if label else "No answer for this page"
            uow.documents.update_page(page)
        detail["pages"] = {p.page_number: p.doc_type.value for p in pages}

    with step(uow, email_id=email_id, request_id=attachment.request_id, name="group") as detail:
        spans = group_pages([
            ClassifiedPage(p.page_number, p.doc_type, p.classification_confidence) for p in pages
        ])  # fmt: skip
        documents = []
        for span in spans:
            doc = Document(
                request_id=attachment.request_id,
                attachment_id=attachment_id,
                doc_type=span.doc_type,
                first_page=span.first_page,
                last_page=span.last_page,
                classification_confidence=span.confidence,
                status=DocumentStatus.SKIPPED
                if span.doc_type is DocType.UNKNOWN
                else DocumentStatus.PENDING,
            )
            uow.documents.add_document(doc)
            documents.append(doc)
        detail["file"] = attachment.filename
        detail["documents"] = [f"{s.doc_type.value} p.{s.first_page}-{s.last_page}" for s in spans]
    return documents
