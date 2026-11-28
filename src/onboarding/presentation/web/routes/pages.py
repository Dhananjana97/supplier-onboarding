"""GET pages: queues dashboard, inbox, email live view, case page, top-bar counts.

Pages read the database through sync sessions in a threadpool (`def` endpoints).
"""

import uuid

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from onboarding.presentation.web import dependencies, views
from onboarding.presentation.web.dependencies import templates

router = APIRouter()


@router.get("/nav/counts", response_class=HTMLResponse)
def nav_counts(request: Request) -> HTMLResponse:
    """Live counts in the top bar (P5), polled every 5 s."""
    with dependencies.session_factory()() as session:
        counts = views.nav_counts(session)
    return templates.TemplateResponse(request, "_counts.html", {"counts": counts})


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request) -> HTMLResponse:
    """Queues dashboard, the officer's home page (D-P8b)."""
    with dependencies.session_factory()() as session:
        data = views.dashboard(session)
    return templates.TemplateResponse(request, "dashboard.html", {"d": data, "nav": "queues"})


def _filters(status: str | None, queue: str | None) -> tuple[str | None, str | None]:
    return (
        status if status in views.EMAIL_FILTERS else None,
        queue if queue in views.QUEUE_FILTERS else None,
    )


@router.get("/inbox", response_class=HTMLResponse)
def inbox(request: Request, status: str | None = None, queue: str | None = None) -> HTMLResponse:
    status, queue = _filters(status, queue)
    with dependencies.session_factory()() as session:
        rows = views.inbox_rows(session, status=status, queue=queue)
    return templates.TemplateResponse(
        request, "inbox.html",
        {"rows": rows, "status": status, "queue": queue, "nav": "inbox",
         "email_filters": views.EMAIL_FILTERS, "queue_filters": views.QUEUE_FILTERS},
    )  # fmt: skip


@router.get("/inbox/rows", response_class=HTMLResponse)
def inbox_rows(
    request: Request, status: str | None = None, queue: str | None = None
) -> HTMLResponse:
    """HTMX partial, polled every 2 s (D-P3j); keeps the filter (D-P8i)."""
    status, queue = _filters(status, queue)
    with dependencies.session_factory()() as session:
        rows = views.inbox_rows(session, status=status, queue=queue)
    return templates.TemplateResponse(request, "_rows.html", {"rows": rows})


@router.get("/emails/{email_id}", response_class=HTMLResponse)
def email_page(request: Request, email_id: uuid.UUID) -> HTMLResponse:
    with dependencies.session_factory()() as session:
        email = views.email_view(session, email_id)
        if email is None:
            raise HTTPException(404, "email not found")
        steps = [views.step_view(s) for s in views.all_steps(session, email_id)]
    return templates.TemplateResponse(
        request, "email.html", {"email": email, "stages": views.timeline(steps), "nav": "inbox"}
    )


@router.get("/requests/{request_id}", response_class=HTMLResponse)
def request_page(request: Request, request_id: uuid.UUID, error: str | None = None) -> HTMLResponse:
    """Full case page (P5): header, documents and fields with corrections, checks, findings by
    risk category, decision log, review actions and the case chat."""
    with dependencies.session_factory()() as session:
        case = views.request_view(session, request_id)
    if case is None:
        raise HTTPException(404, "request not found")
    return templates.TemplateResponse(
        request, "request.html", {"case": case, "error": error, "nav": "queues"}
    )
