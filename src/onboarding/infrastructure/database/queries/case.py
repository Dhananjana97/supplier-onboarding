"""The case page (P5): everything stored about one onboarding request."""

import uuid

from sqlalchemy import select

from onboarding.application.queries.dtos import CaseData
from onboarding.infrastructure.database.models import (
    Attachment,
    ChatMessage,
    CheckResult,
    Decision,
    Document,
    Email,
    ExtractedField,
    Finding,
    OnboardingRequest,
    Page,
    PipelineStep,
)
from onboarding.infrastructure.database.queries._base import SqlQueries, decision_row, step_row


def _latest_step(session, request_id: uuid.UUID, name: str) -> PipelineStep | None:
    return session.scalar(
        select(PipelineStep)
        .where(PipelineStep.request_id == request_id, PipelineStep.step == name)
        .order_by(PipelineStep.started_at.desc())
    )


class SqlCaseQueries(SqlQueries):
    def case(self, request_id: uuid.UUID) -> CaseData | None:
        with self._session_factory() as session:
            request = session.get(OnboardingRequest, request_id)
            if request is None:
                return None
            email = session.get(Email, request.email_id)
            routing = _latest_step(session, request_id, "routing")
            agent = _latest_step(session, request_id, "agent")
            return {
                "id": request.id,
                "email_id": email.id,
                "subject": email.subject or "(no subject)",
                "sender": email.from_address,
                "status": request.status.value,
                "category": request.supplier_category.value if request.supplier_category else None,
                "confidence": request.confidence_score,
                "confidence_level": (
                    request.confidence_level.value if request.confidence_level else None
                ),
                "confidence_reasons": request.confidence_reasons or [],
                "trace_url": request.langsmith_trace_url,
                "routing_reasons": (routing.detail or {}).get("reasons", []) if routing else [],
                "agent_step": step_row(agent) if agent else None,
                "decisions": [
                    decision_row(d)
                    for d in session.scalars(
                        select(Decision)
                        .where(Decision.request_id == request_id)
                        .order_by(Decision.created_at)
                    )
                ],
                "chat": [
                    {
                        "role": m.role.value,
                        "content": m.content,
                        "citations": m.citations or [],
                        "unverified": m.unverified,
                        "trace_url": m.langsmith_trace_url,
                        "at": m.created_at,
                    }
                    for m in session.scalars(
                        select(ChatMessage)
                        .where(ChatMessage.request_id == request_id)
                        .order_by(ChatMessage.created_at)
                    )
                ],
                "files": self._files(session, request_id),
                "findings": [
                    {
                        "id": str(f.id),
                        "risk": f.risk_category.value,
                        "severity": f.severity.value,
                        "message": f.message,
                        "source": f.source.value,
                        "ref": f.citation_ref,
                        "citation_kind": f.citation_kind.value if f.citation_kind else None,
                        "citation_text": f.citation_text,
                    }
                    for f in session.scalars(
                        select(Finding)
                        .where(Finding.request_id == request_id)
                        .order_by(Finding.created_at)
                    )
                ],
                "checks": [
                    {"name": c.check_name, "outcome": c.outcome.value, "detail": c.detail}
                    for c in session.scalars(
                        select(CheckResult)
                        .where(CheckResult.request_id == request_id)
                        .order_by(CheckResult.created_at)
                    )
                ],
            }

    @staticmethod
    def _files(session, request_id: uuid.UUID) -> list:
        attachments = session.scalars(
            select(Attachment)
            .where(Attachment.request_id == request_id)
            .order_by(Attachment.created_at)
        ).all()
        files = []
        for a in attachments:
            pages = session.scalars(
                select(Page).where(Page.attachment_id == a.id).order_by(Page.page_number)
            ).all()
            docs = session.scalars(
                select(Document).where(Document.attachment_id == a.id).order_by(Document.first_page)
            ).all()
            files.append({
                "id": a.id,
                "filename": a.filename,
                "content_type": a.content_type,
                "type": a.content_type.split("/")[-1].split(".")[-1],
                "status": a.status.value,
                "error": a.error,
                "pages": [
                    {
                        "number": p.page_number,
                        "kind": "image" if p.image_path else "text",
                        "doc_type": p.doc_type.value if p.doc_type else None,
                        "confidence": p.classification_confidence,
                        "reason": p.classification_reason,
                    }
                    for p in pages
                ],
                "documents": [
                    {
                        "doc_type": d.doc_type.value,
                        "pages": f"{d.first_page}" if d.first_page == d.last_page
                        else f"{d.first_page}–{d.last_page}",
                        "status": d.status.value,
                        "fields": [
                            {
                                "id": f.id, "name": f.name, "value": f.value,
                                "normalised": f.normalised_value, "confidence": f.confidence,
                                "quote": f.source_quote, "page": f.page_number,
                                "corrected_value": f.corrected_value,
                                "corrected_by": f.corrected_by, "corrected_at": f.corrected_at,
                                "correction_note": f.correction_note,
                            }
                            for f in session.scalars(
                                select(ExtractedField)
                                .where(ExtractedField.document_id == d.id)
                                .order_by(ExtractedField.created_at)
                            )
                        ],
                    }
                    for d in docs
                ],
            })  # fmt: skip
        return files
