import uuid
from collections.abc import Iterable

from sqlalchemy import select

from onboarding.domain.entities import Document, ExtractedField, Page
from onboarding.domain.enums import DocumentStatus
from onboarding.infrastructure.database import models
from onboarding.infrastructure.database.repositories._base import SqlRepository


class SqlDocumentRepository(SqlRepository):
    def pages(self, attachment_id: uuid.UUID) -> list[Page]:
        query = (
            select(models.Page)
            .where(models.Page.attachment_id == attachment_id)
            .order_by(models.Page.page_number)
        )
        return self._list(Page, query)

    def add_page(self, page: Page) -> None:
        self._add(page)

    def update_page(self, page: Page) -> None:
        self._update(page)

    def documents(
        self, request_id: uuid.UUID, *, statuses: Iterable[DocumentStatus] | None = None
    ) -> list[Document]:
        query = select(models.Document).where(models.Document.request_id == request_id)
        if statuses is not None:
            query = query.where(models.Document.status.in_(list(statuses)))
        query = query.order_by(models.Document.created_at, models.Document.first_page)
        return self._list(Document, query)

    def get_document(self, document_id: uuid.UUID) -> Document | None:
        return self._get(Document, document_id)

    def add_document(self, document: Document) -> None:
        self._add(document)

    def update_document(self, document: Document) -> None:
        self._update(document)

    def fields(self, document_id: uuid.UUID) -> list[ExtractedField]:
        query = (
            select(models.ExtractedField)
            .where(models.ExtractedField.document_id == document_id)
            .order_by(models.ExtractedField.created_at)
        )
        return self._list(ExtractedField, query)

    def get_field(self, field_id: uuid.UUID) -> ExtractedField | None:
        return self._get(ExtractedField, field_id)

    def add_field(self, field: ExtractedField) -> None:
        self._add(field)

    def update_field(self, field: ExtractedField) -> None:
        self._update(field)
