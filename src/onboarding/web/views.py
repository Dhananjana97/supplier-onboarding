"""Read models for the pages: plain dicts built from the database (sync, run in a threadpool)."""

import html
import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from onboarding.infrastructure.models import (
    ChatMessage,
    Decision,
    Email,
    OnboardingRequest,
    PipelineStep,
)

STEP_LABELS = {
    "read_file": "File read",
    "classify": "Pages classified",
    "group": "Documents found",
    "extract": "Fields extracted",
    "assemble_request": "Request assembled",
    "checks": "Policy checks run",
    "duplicate_check": "Existing supplier check",
    "bank_change_check": "Bank-detail change check",
    "agent": "Verification agent",
    "confidence": "Confidence scored",
    "routing": "Routed to a queue",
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
            "request_id": r.id if r else None,
            "confidence": r.confidence_score if r else None,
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


def request_view(session: Session, request_id: uuid.UUID) -> dict[str, Any] | None:
    """Basic read-only case page (P6)."""
    from onboarding.infrastructure.models import (
        Attachment,
        CheckResult,
        Document,
        ExtractedField,
        Finding,
        Page,
    )

    request = session.get(OnboardingRequest, request_id)
    if request is None:
        return None
    email = session.get(Email, request.email_id)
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
            "filename": a.filename,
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
                            "id": f.id,
                            "name": f.name,
                            "value": f.value,
                            "normalised": f.normalised_value,
                            "confidence": f.confidence,
                            "quote": f.source_quote,
                            "page": f.page_number,
                            "corrected_value": f.corrected_value,
                            "corrected_by": f.corrected_by,
                            "corrected_at": f.corrected_at,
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
    findings = session.scalars(
        select(Finding).where(Finding.request_id == request_id).order_by(Finding.created_at)
    ).all()
    return {
        "id": request.id,
        "email_id": email.id,
        "subject": email.subject or "(no subject)",
        "sender": email.from_address,
        "status": request.status.value,
        "category": request.supplier_category.value if request.supplier_category else None,
        "confidence": request.confidence_score,
        "confidence_level": request.confidence_level.value if request.confidence_level else None,
        "confidence_reasons": request.confidence_reasons or [],
        "trace_url": request.langsmith_trace_url,
        "routing_reasons": _routing_reasons(session, request_id),
        "open": request.status.value in ("fast_track", "needs_attention", "high_risk"),
        "approval": _approval(session, request),
        "decisions": [
            {"action": d.action.value, "officer": d.officer, "note": d.note, "at": d.created_at}
            for d in session.scalars(
                select(Decision)
                .where(Decision.request_id == request_id)
                .order_by(Decision.created_at)
            )
        ],
        "chat": [
            {
                "role": m.role.value,
                "html": render_answer(m.content, m.citations or []),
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
        "files": files,
        "findings": [
            {
                "risk": f.risk_category.value,
                "severity": f.severity.value,
                "message": f.message,
                "source": f.source.value,
                "ref": f.citation_ref,
                "citation_kind": f.citation_kind.value if f.citation_kind else None,
                "citation_text": f.citation_text,
            }
            for f in findings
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


def _routing_reasons(session: Session, request_id: uuid.UUID) -> list[str]:
    row = session.scalar(
        select(PipelineStep)
        .where(PipelineStep.request_id == request_id, PipelineStep.step == "routing")
        .order_by(PipelineStep.started_at.desc())
    )
    return (row.detail or {}).get("reasons", []) if row else []


def _approval(session: Session, request: OnboardingRequest) -> dict[str, Any]:
    from onboarding.application.review import approval_verdict

    verdict = approval_verdict(session, request)
    return {
        "ok": verdict.ok,
        "reason": verdict.reason,
        "note_required": request.status.value == "high_risk",
    }


_MARKER = re.compile(r"\[\[(policy|supplier|document):([^\]]+)\]\]")


def render_answer(content: str, citations: list[dict[str, str]]) -> str:
    """Chat text → HTML: escaped, line breaks kept, citation markers as labelled badges (D-P7i)."""
    labels = {(c["kind"], c["ref"]): c["label"] for c in citations}
    out, last = [], 0
    for m in _MARKER.finditer(content):
        out.append(html.escape(content[last : m.start()]))
        label = labels.get((m.group(1), m.group(2).strip()), m.group(2))
        icon = {"policy": "📘", "supplier": "🏢", "document": "📄"}[m.group(1)]
        out.append(
            f'<span class="cite" title="{html.escape(m.group(1))}">{icon} {html.escape(label)}</span>'
        )
        last = m.end()
    out.append(html.escape(content[last:]))
    return "".join(out).replace("\n", "<br>")
