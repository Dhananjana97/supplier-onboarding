"""GET pages: queues dashboard, inbox, email live view, case page, top-bar counts.

Pages read through the read-model queries (D-R3) in a threadpool (`def` endpoints).
"""

import uuid

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from onboarding.application.use_cases import review_case
from onboarding.presentation.web import dependencies, view_helpers
from onboarding.presentation.web.dependencies import templates

router = APIRouter()


@router.get("/nav/counts", response_class=HTMLResponse)
def nav_counts(request: Request) -> HTMLResponse:
    """Live counts in the top bar (P5), polled every 5 s."""
    counts = dependencies.inbox_queries().nav_counts()
    return templates.TemplateResponse(request, "_counts.html", {"counts": counts})


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request) -> HTMLResponse:
    """Queues dashboard, the officer's home page (D-P8b)."""
    data = view_helpers.dashboard(
        dependencies.dashboard_queries(), dependencies.inbox_queries().nav_counts()
    )
    return templates.TemplateResponse(request, "dashboard.html", {"d": data, "nav": "queues"})


def _filters(status: str | None, queue: str | None) -> tuple[str | None, str | None]:
    return (
        status if status in view_helpers.EMAIL_FILTERS else None,
        queue if queue in view_helpers.QUEUE_FILTERS else None,
    )


@router.get("/inbox", response_class=HTMLResponse)
def inbox(request: Request, status: str | None = None, queue: str | None = None) -> HTMLResponse:
    status, queue = _filters(status, queue)
    rows = dependencies.inbox_queries().rows(status=status, queue=queue)
    return templates.TemplateResponse(
        request, "inbox.html",
        {"rows": rows, "status": status, "queue": queue, "nav": "inbox",
         "email_filters": view_helpers.EMAIL_FILTERS,
         "queue_filters": view_helpers.QUEUE_FILTERS},
    )  # fmt: skip


@router.get("/inbox/rows", response_class=HTMLResponse)
def inbox_rows(
    request: Request, status: str | None = None, queue: str | None = None
) -> HTMLResponse:
    """HTMX partial, polled every 2 s (D-P3j); keeps the filter (D-P8i)."""
    status, queue = _filters(status, queue)
    rows = dependencies.inbox_queries().rows(status=status, queue=queue)
    return templates.TemplateResponse(request, "_rows.html", {"rows": rows})


@router.get("/emails/{email_id}", response_class=HTMLResponse)
def email_page(request: Request, email_id: uuid.UUID) -> HTMLResponse:
    queries = dependencies.email_queries()
    email = queries.email(email_id)
    if email is None:
        raise HTTPException(404, "email not found")
    steps = [view_helpers.step_view(s) for s in queries.steps(email_id)]
    return templates.TemplateResponse(
        request,
        "email.html",
        {"email": email, "stages": view_helpers.timeline(steps), "nav": "inbox"},
    )


@router.get("/requests/{request_id}", response_class=HTMLResponse)
def request_page(request: Request, request_id: uuid.UUID, error: str | None = None) -> HTMLResponse:
    """Full case page (P5): header, documents and fields with corrections, checks, findings by
    risk category, decision log, review actions and the case chat."""
    data = dependencies.case_queries().case(request_id)
    if data is None:
        raise HTTPException(404, "request not found")
    verdict = review_case.approval_status(dependencies.unit_of_work(), request_id)
    approval = {
        "ok": verdict.ok,
        "reason": verdict.reason,
        "note_required": data["status"] == "high_risk",
    }
    return templates.TemplateResponse(
        request,
        "request.html",
        {"case": view_helpers.case_page(data, approval), "error": error, "nav": "queues"},
    )
