import uuid
from collections.abc import Iterable

from sqlalchemy import select, update

from onboarding.domain.entities import Attachment, OnboardingRequest
from onboarding.domain.enums import AttachmentStatus, RequestStatus
from onboarding.infrastructure.database import models
from onboarding.infrastructure.database.repositories._base import SqlRepository


class SqlRequestRepository(SqlRepository):
    def get(self, request_id: uuid.UUID) -> OnboardingRequest | None:
        return self._get(OnboardingRequest, request_id)

    def id_by_email(self, email_id: uuid.UUID) -> uuid.UUID | None:
        return self.session.scalar(
            select(models.OnboardingRequest.id).where(models.OnboardingRequest.email_id == email_id)
        )

    def add(self, request: OnboardingRequest) -> None:
        self._add(request)

    def update(self, request: OnboardingRequest) -> None:
        self._update(request)

    def claim(self, request_id: uuid.UUID) -> bool:
        result = self.session.execute(
            update(models.OnboardingRequest)
            .where(models.OnboardingRequest.id == request_id)
            .where(models.OnboardingRequest.status == RequestStatus.PENDING)
            .values(status=RequestStatus.PROCESSING)
        )
        return result.rowcount == 1

    def attachments(
        self, request_id: uuid.UUID, *, statuses: Iterable[AttachmentStatus] | None = None
    ) -> list[Attachment]:
        query = select(models.Attachment).where(models.Attachment.request_id == request_id)
        if statuses is not None:
            query = query.where(models.Attachment.status.in_(list(statuses)))
        return self._list(Attachment, query.order_by(models.Attachment.created_at))

    def get_attachment(self, attachment_id: uuid.UUID) -> Attachment | None:
        return self._get(Attachment, attachment_id)

    def add_attachment(self, attachment: Attachment) -> None:
        self._add(attachment)

    def update_attachment(self, attachment: Attachment) -> None:
        self._update(attachment)
