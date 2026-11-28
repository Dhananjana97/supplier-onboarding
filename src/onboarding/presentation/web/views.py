"""Read models for the pages: plain dicts built from the database (sync, run in a threadpool)."""

import html
import re
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from onboarding.infrastructure.database.models import (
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


def inbox_rows(
    session: Session, limit: int = 200, status: str | None = None, queue: str | None = None
) -> list[dict[str, Any]]:
    """Inbox list, optionally filtered by email status and / or request queue (D-P8i)."""
    query = select(Email, OnboardingRequest).outerjoin(
        OnboardingRequest, OnboardingRequest.email_id == Email.id
    )
    if status:
        query = query.where(Email.status == status)
    if queue:
        query = query.where(OnboardingRequest.status == queue)
    rows = session.execute(query.order_by(Email.created_at.desc()).limit(limit)).all()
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


EMAIL_FILTERS = ["received", "onboarding", "not_onboarding", "flagged", "failed"]
QUEUE_FILTERS = ["processing", "fast_track", "needs_attention", "high_risk", "approved", "rejected"]
QUEUES = [
    ("fast_track", "Fast-track", "ok"),
    ("needs_attention", "Needs attention", "warn"),
    ("high_risk", "High risk", "risk"),
]


def nav_counts(session: Session) -> dict[str, int]:
    def count(q):
        return session.scalar(select(func.count()).select_from(q.subquery())) or 0

    return {
        "needs_attention": count(
            select(OnboardingRequest.id).where(OnboardingRequest.status == "needs_attention")
        ),
        "high_risk": count(
            select(OnboardingRequest.id).where(OnboardingRequest.status == "high_risk")
        ),
        "flagged": count(select(Email.id).where(Email.status == "flagged")),
    }


def dashboard(session: Session, newest: int = 6) -> dict[str, Any]:
    """Queues dashboard (D-P8b): the three queues with counts and their newest cases."""
    columns = []
    for value, title, tone in QUEUES:
        total = session.scalar(
            select(func.count())
            .select_from(OnboardingRequest)
            .where(OnboardingRequest.status == value)
        )
        rows = session.execute(
            select(OnboardingRequest, Email)
            .join(Email, Email.id == OnboardingRequest.email_id)
            .where(OnboardingRequest.status == value)
            .order_by(OnboardingRequest.created_at.desc())
            .limit(newest)
        ).all()
        columns.append({
            "value": value, "title": title, "tone": tone, "count": total or 0,
            "cases": [
                {"id": r.id, "subject": e.subject or "(no subject)", "sender": e.from_address,
                 "confidence": r.confidence_score, "at": r.created_at}
                for r, e in rows
            ],
        })  # fmt: skip
    in_progress = session.scalar(
        select(func.count())
        .select_from(OnboardingRequest)
        .where(OnboardingRequest.status.in_(["pending", "processing"]))
    )
    decided = {
        k: session.scalar(
            select(func.count()).select_from(OnboardingRequest).where(OnboardingRequest.status == k)
        )
        for k in ("approved", "rejected")
    }
    return {"queues": columns, "in_progress": in_progress or 0, **decided, **nav_counts(session)}


STAGES = [
    (
        "intake",
        "Intake",
        {
            "received",
            "gate",
            "officer_decision",
            "request_created",
            "attachments_stored",
            "process_request",
        },
    ),
    ("reading", "Reading", {"read_file", "classify", "group", "extract", "assemble_request"}),
    (
        "verification",
        "Verification",
        {"checks", "duplicate_check", "bank_change_check", "agent", "confidence"},
    ),
    ("decision", "Decision", {"routing", "approved", "rejected"}),
]


def timeline(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Steps grouped into the four stages (D-P8h), each with a status and total duration."""
    stages = []
    for key, title, names in STAGES:
        items = [s for s in steps if s["step"] in names]
        statuses = {s["status"] for s in items}
        if not items:
            status = "pending"
        elif "failed" in statuses:
            status = "failed"
        elif "started" in statuses:
            status = "running"
        else:
            status = "done"
        duration = sum(s["duration"] or 0 for s in items)
        stages.append(
            {"key": key, "title": title, "status": status, "steps": items, "duration": duration}
        )
    return stages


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
    from onboarding.infrastructure.database.models import (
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
        "agent": _agent_panel(session, request_id, findings),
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
                "id": str(f.id),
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
    from onboarding.application.use_cases.review_case import approval_verdict
    from onboarding.presentation.web import dependencies  # lazily: dependencies imports views

    # Until the page queries move to read models (step 6), the rule runs on its own unit of work
    with dependencies.unit_of_work() as uow:
        verdict = approval_verdict(uow, uow.requests.get(request.id))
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
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", "".join(out))  # Markdown bold
    return text.replace("\n", "<br>")


TONES = {
    "ok": {"fast_track", "onboarding", "pass", "done", "approved", "extracted", "high"},
    "warn": {"needs_attention", "flagged", "skipped", "medium", "running", "low_confidence"},
    "risk": {"high_risk", "failed", "fail", "rejected", "unsupported"},
    "info": {"processing", "pending", "received", "started", "stored", "extracting"},
}
LABELS = {"fast_track": "Fast-track", "needs_attention": "Needs attention", "high_risk": "High risk",
          "not_onboarding": "Not onboarding"}  # fmt: skip


def tone(value: object) -> str:
    """Status → badge tone (P2)."""
    v = str(value or "")
    return next((t for t, values in TONES.items() if v in values), "neutral")


def label(value: object) -> str:
    v = str(value or "")
    return LABELS.get(v, v.replace("_", " ").capitalize())


def _agent_panel(session: Session, request_id: uuid.UUID, findings) -> dict[str, Any] | None:
    """Agent + RAG panel (D-P8j): each tool call with its query and retrieved items (citation,
    title, score), linked to the findings that cite those items. Queries are as the agent sent
    them after redaction restore; supplier results never hold bank details (D-P5c)."""
    step = session.scalar(
        select(PipelineStep)
        .where(PipelineStep.request_id == request_id, PipelineStep.step == "agent")
        .order_by(PipelineStep.started_at.desc())
    )
    if step is None:
        return None
    detail = step.detail or {}
    cited: dict[str, list[str]] = {}
    for f in findings:
        if f.citation_ref:
            cited.setdefault(f.citation_ref, []).append(str(f.id))
    calls = []
    for c in detail.get("tool_calls", []):
        hits = []
        for r in c.get("results", []):
            ref = r.get("ref") or r.get("supplier_id")
            hits.append({
                "ref": r.get("ref"), "title": r.get("title") or r.get("name"),
                "kind": "policy" if r.get("ref") else "supplier", "score": r.get("score"),
                "findings": cited.get(ref, []),
            })  # fmt: skip
        calls.append({
            "tool": c.get("tool"), "query": (c.get("input") or {}).get("query"),
            "hits": hits, "error": c.get("error"),
        })  # fmt: skip
    return {
        "status": step.status.value, "summary": detail.get("summary"), "turns": detail.get("turns"),
        "calls": calls, "kept": detail.get("kept", []), "dropped": detail.get("dropped", []),
        "error": detail.get("error"),
    }  # fmt: skip
