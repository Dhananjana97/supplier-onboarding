"""Per-email live view (T48): the email header and its pipeline steps."""

import uuid

from sqlalchemy import select

from onboarding.application.queries.dtos import AttachmentFile, EmailView, StepRow
from onboarding.infrastructure.database.models import (
    Attachment,
    Decision,
    Email,
    OnboardingRequest,
    PipelineStep,
)
from onboarding.infrastructure.database.queries._base import SqlQueries, decision_row, step_row


class SqlEmailLiveQueries(SqlQueries):
    def email(self, email_id: uuid.UUID) -> EmailView | None:
        with self._session_factory() as session:
            email = session.get(Email, email_id)
            if email is None:
                return None
            request = session.scalar(
                select(OnboardingRequest).where(OnboardingRequest.email_id == email_id)
            )
            attachments = (
                session.scalars(
                    select(Attachment)
                    .where(Attachment.request_id == request.id)
                    .order_by(Attachment.created_at)
                ).all()
                if request
                else []
            )
            decisions = session.scalars(
                select(Decision).where(Decision.email_id == email_id).order_by(Decision.created_at)
            ).all()
            return {
                "id": email.id,
                "sender": email.from_address,
                "to": email.to_address,
                "subject": email.subject or "(no subject)",
                "received_at": email.received_at or email.created_at,
                "body": email.body_text or "",
                "status": email.status.value,
                "reason": email.status_reason,
                "gate_method": email.gate_method.value if email.gate_method else None,
                "request": {"id": request.id, "status": request.status.value} if request else None,
                "attachments": [
                    {
                        "id": a.id,
                        "filename": a.filename,
                        "type": a.content_type,
                        "size": a.size_bytes,
                        "status": a.status.value,
                    }
                    for a in attachments
                ],
                "decisions": [decision_row(d) for d in decisions],
            }

    def steps(self, email_id: uuid.UUID) -> list[StepRow]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(PipelineStep)
                .where(PipelineStep.email_id == email_id)
                .order_by(PipelineStep.started_at)
            ).all()
            return [step_row(s) for s in rows]

    def attachment(self, email_id: uuid.UUID, attachment_id: uuid.UUID) -> AttachmentFile | None:
        with self._session_factory() as session:
            a = session.scalar(
                select(Attachment)
                .join(OnboardingRequest, Attachment.request_id == OnboardingRequest.id)
                .where(Attachment.id == attachment_id, OnboardingRequest.email_id == email_id)
            )
            if a is None:
                return None
            return {
                "filename": a.filename,
                "content_type": a.content_type,
                "storage_path": a.storage_path,
                "status": a.status.value,
            }
