"""Display helpers for the pages: labels, badge tones, the four-stage timeline, the chat answer
as HTML, and the page dicts the templates read, assembled from the read models (D-R3)."""

import html
import re
from typing import Any

from onboarding.application.queries.dtos import CaseData, FindingRow, NavCounts, StepRow
from onboarding.application.queries.interfaces import DashboardQueries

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


EMAIL_FILTERS = ["received", "onboarding", "not_onboarding", "flagged", "failed"]
QUEUE_FILTERS = ["processing", "fast_track", "needs_attention", "high_risk", "approved", "rejected"]
QUEUES = [
    ("fast_track", "Fast-track", "ok"),
    ("needs_attention", "Needs attention", "warn"),
    ("high_risk", "High risk", "risk"),
]


def dashboard(queries: DashboardQueries, counts: NavCounts, newest: int = 6) -> dict[str, Any]:
    """Queues dashboard (D-P8b): the three queues with counts and their newest cases."""
    columns = [
        {"value": value, "title": title, "tone": tone, **queries.queue(value, newest)}
        for value, title, tone in QUEUES
    ]
    return {
        "queues": columns,
        "in_progress": queries.count(["pending", "processing"]),
        "approved": queries.count(["approved"]),
        "rejected": queries.count(["rejected"]),
        **counts,
    }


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


def step_view(s: StepRow) -> dict[str, Any]:
    duration = None
    if s["finished_at"] and s["started_at"]:
        duration = (s["finished_at"] - s["started_at"]).total_seconds()
    return {
        "id": s["id"],
        "step": s["step"],
        "label": STEP_LABELS.get(s["step"], s["step"]),
        "status": s["status"],
        "detail": s["detail"],
        "started_at": s["started_at"],
        "duration": duration,
    }


def case_page(data: CaseData, approval: dict[str, Any]) -> dict[str, Any]:
    """What request.html reads: the stored case plus the approval verdict, the agent panel and
    the chat rendered as HTML."""
    page = {k: v for k, v in data.items() if k not in ("agent_step", "chat")}
    return {
        **page,
        "agent": agent_panel(data["agent_step"], data["findings"]),
        "open": data["status"] in ("fast_track", "needs_attention", "high_risk"),
        "approval": approval,
        "chat": [
            {
                "role": m["role"],
                "html": render_answer(m["content"], m["citations"]),
                "unverified": m["unverified"],
                "trace_url": m["trace_url"],
                "at": m["at"],
            }
            for m in data["chat"]
        ],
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


def agent_panel(step: StepRow | None, findings: list[FindingRow]) -> dict[str, Any] | None:
    """Agent + RAG panel (D-P8j): each tool call with its query and retrieved items (citation,
    title, score), linked to the findings that cite those items. Queries are as the agent sent
    them after redaction restore; supplier results never hold bank details (D-P5c)."""
    if step is None:
        return None
    detail = step["detail"]
    cited: dict[str, list[str]] = {}
    for f in findings:
        if f["ref"]:
            cited.setdefault(f["ref"], []).append(f["id"])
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
        "status": step["status"], "summary": detail.get("summary"), "turns": detail.get("turns"),
        "calls": calls, "kept": detail.get("kept", []), "dropped": detail.get("dropped", []),
        "error": detail.get("error"),
    }  # fmt: skip
