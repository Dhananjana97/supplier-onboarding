"""Read models for the pages: plain dicts built from the database (sync, run in a threadpool)."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from onboarding.infrastructure.models import Decision, Email, OnboardingRequest, PipelineStep

STEP_LABELS = {
    "received": "Email received and saved",
    "gate": "Is it an onboarding request?",
    "officer_decision": "Officer decision",
    "request_created": "Onboarding request created",
    "attachments_stored": "Attachments stored",
    "process_request": "Processing started",
}


def inbox_rows(session: Session, limit: int = 200) -> list[dict[str, Any]]:
    rows = session.execute(
        select(Email, OnboardingRequest)
        .outerjoin(OnboardingRequest, OnboardingRequest.email_id == Email.id)
        .order_by(Email.created_at.desc())
        .limit(limit)
    ).all()
    return [
        {
            "id": e.id,
            "received_at": e.received_at or e.created_at,
            "sender": e.from_address,
            "subject": e.subject or "(no subject)",
            "status": e.status.value,
            "reason": e.status_reason,
            "gate_method": e.gate_method.value if e.gate_method else None,
            "request_status": r.status.value if r else None,
        }
        for e, r in rows
    ]


def step_view(s: PipelineStep) -> dict[str, Any]:
    duration = None
    if s.finished_at and s.started_at:
        duration = (s.finished_at - s.started_at).total_seconds()
    return {
        "id": str(s.id),
        "step": s.step,
        "label": STEP_LABELS.get(s.step, s.step),
        "status": s.status.value,
        "detail": s.detail or {},
        "started_at": s.started_at,
        "duration": duration,
    }


def email_view(session: Session, email_id: uuid.UUID) -> dict[str, Any] | None:
    email = session.get(Email, email_id)
    if email is None:
        return None
    request = session.scalar(
        select(OnboardingRequest).where(OnboardingRequest.email_id == email_id)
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
            {"filename": a.filename, "type": a.content_type, "size": a.size_bytes}
            for a in (request.attachments if request else [])
        ],
        "decisions": [
            {"action": d.action.value, "officer": d.officer, "note": d.note, "at": d.created_at}
            for d in decisions
        ],
    }


def all_steps(session: Session, email_id: uuid.UUID) -> list[PipelineStep]:
    return list(
        session.scalars(
            select(PipelineStep)
            .where(PipelineStep.email_id == email_id)
            .order_by(PipelineStep.started_at)
        ).all()
    )
