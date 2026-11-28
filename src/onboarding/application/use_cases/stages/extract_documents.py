"""extract_document: one call → validate (D-P4g) → retry the failed fields once (T11) →
normalise (D-P4i) → confidence caps (D-P4f/h) → extracted_field rows (R18, R19)."""

import uuid

from onboarding.application.agent.prompts import prompt
from onboarding.application.steps import step
from onboarding.application.use_cases.stages.read_files import page_blocks
from onboarding.domain.entities import Document, ExtractedField, Page
from onboarding.domain.enums import DocumentStatus
from onboarding.domain.interfaces.llm import LLM
from onboarding.domain.interfaces.storage import FileStorage
from onboarding.domain.interfaces.unit_of_work import UnitOfWork
from onboarding.domain.rules.extraction.document_schema import DocumentSchema
from onboarding.domain.rules.extraction.extraction import (
    CheckedField,
    FieldAnswer,
    check_field,
    extraction_model,
    field_confidence,
)

MAX_PAGES = 10  # D-P4c2


def _call(llm: LLM, schema: DocumentSchema, blocks: list[dict], intro: str, only=None) -> dict:
    model = extraction_model(schema, only)
    result = llm.structured(
        "extract",
        [{"role": "user", "content": [{"type": "text", "text": intro}, *blocks]}],
        model,
        system=prompt("extract"),
        max_tokens=8000,
    )
    return {name: getattr(result, name) for name in model.model_fields}


def extract_document(
    uow: UnitOfWork,
    document_id: uuid.UUID,
    email_id: uuid.UUID,
    pages: list[Page],
    schema: DocumentSchema,
    llm: LLM,
    storage: FileStorage,
) -> Document:
    document = uow.documents.get_document(document_id)
    filename = uow.requests.get_attachment(document.attachment_id).filename
    doc_pages = [p for p in pages if document.first_page <= p.page_number <= document.last_page]
    sent = doc_pages[:MAX_PAGES]
    page_texts = {p.page_number: p.markdown for p in sent if p.markdown}
    blocks = page_blocks(sent, storage)
    intro = f"File: {filename}. Document type: {schema.title}. {schema.description}"

    with step(uow, email_id=email_id, request_id=document.request_id, name="extract") as detail:
        detail["document"] = f"{schema.doc_type.value} p.{document.first_page}-{document.last_page}"
        answers: dict[str, FieldAnswer] = _call(llm, schema, blocks, intro)
        checked = {n: check_field(schema.field(n), a, page_texts) for n, a in answers.items()}

        failed = {n: c for n, c in checked.items() if c.problems}
        if failed:
            reasons = "\n".join(f"- {n}: {'; '.join(c.problems)}" for n, c in failed.items())
            retry = _call(
                llm, schema, blocks, f"{intro}\n\n{prompt('retry')}{reasons}", list(failed)
            )
            for name, answer in retry.items():
                rechecked = check_field(schema.field(name), answer, page_texts)
                # keep the retry unless it lost a value the first answer had
                if rechecked.answer.value is not None or checked[name].answer.value is None:
                    checked[name] = rechecked

        for spec in schema.fields:
            c: CheckedField = checked[spec.name]
            still_invalid = bool(c.problems) and c.answer.value is not None
            uow.documents.add_field(
                ExtractedField(
                    document_id=document_id,
                    name=spec.name,
                    value=c.answer.value,
                    normalised_value=c.normalised,
                    confidence=field_confidence(c, still_invalid),
                    source_quote=c.answer.source_quote,
                    page_number=c.page_number,
                )
            )
        document = uow.documents.get_document(document_id)
        document.status = DocumentStatus.EXTRACTED
        uow.documents.update_document(document)
        detail["found"] = sum(1 for c in checked.values() if c.answer.value is not None)
        detail["null"] = [n for n, c in checked.items() if c.answer.value is None]
        detail["retried"] = list(failed)
        detail["still_invalid"] = [n for n, c in checked.items() if c.problems and c.answer.value]
        if len(doc_pages) > MAX_PAGES:
            detail["pages_not_sent"] = len(doc_pages) - MAX_PAGES
    return document
