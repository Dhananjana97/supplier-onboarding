"""FastAPI application: inbox, per-email live view, officer actions and health.

Pages read the database through sync sessions in a threadpool (`def` endpoints and
`run_in_threadpool`), the same use cases the worker calls.
"""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from onboarding.application import flagged
from onboarding.infrastructure.config import get_settings
from onboarding.infrastructure.db import sync_sessionmaker
from onboarding.infrastructure.storage import LocalStorage
from onboarding.web import views
from onboarding.web.health import check_health

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
app = FastAPI(title="Supplier Onboarding Agent")

STREAM_POLL_SECONDS = 1.0  # T48


def _dispatcher():
    from onboarding.worker.dispatch import CeleryDispatcher  # imported lazily: needs the broker

    return CeleryDispatcher()


@app.get("/health")
async def health() -> JSONResponse:
    h = await check_health()
    body = {"ok": h.ok, "database": h.database, "broker": h.broker, "workers": h.workers}
    return JSONResponse(body, status_code=200 if h.ok else 503)


@app.get("/status", response_class=HTMLResponse)
async def status(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "home.html", {"health": await check_health()})


@app.get("/", response_class=HTMLResponse)
def inbox(request: Request) -> HTMLResponse:
    with sync_sessionmaker()() as session:
        rows = views.inbox_rows(session)
    return templates.TemplateResponse(
        request, "inbox.html", {"rows": rows, "inbox_dir": get_settings().inbox_dir}
    )


@app.get("/inbox/rows", response_class=HTMLResponse)
def inbox_rows(request: Request) -> HTMLResponse:
    """HTMX partial, polled every 2 s (D-P3j)."""
    with sync_sessionmaker()() as session:
        rows = views.inbox_rows(session)
    return templates.TemplateResponse(request, "_rows.html", {"rows": rows})


def _email_or_404(email_id: uuid.UUID) -> dict:
    with sync_sessionmaker()() as session:
        email = views.email_view(session, email_id)
    if email is None:
        raise HTTPException(404, "email not found")
    return email


@app.get("/emails/{email_id}", response_class=HTMLResponse)
def email_page(request: Request, email_id: uuid.UUID) -> HTMLResponse:
    email = _email_or_404(email_id)
    with sync_sessionmaker()() as session:
        steps = [views.step_view(s) for s in views.all_steps(session, email_id)]
    return templates.TemplateResponse(request, "email.html", {"email": email, "steps": steps})


def _snapshot(email_id: uuid.UUID) -> tuple[dict, list[dict]]:
    with sync_sessionmaker()() as session:
        email = views.email_view(session, email_id) or {}
        steps = [views.step_view(s) for s in views.all_steps(session, email_id)]
    return email, steps


@app.get("/emails/{email_id}/stream")
async def email_stream(request: Request, email_id: uuid.UUID) -> StreamingResponse:
    """Server-sent events: each changed step, and the email header when its status changes."""
    step_template = templates.get_template("_step.html")
    header_template = templates.get_template("_email_status.html")

    async def events() -> AsyncIterator[str]:
        sent_steps: dict[str, str] = {}
        sent_header = ""
        while not await request.is_disconnected():
            email, steps = await run_in_threadpool(_snapshot, email_id)
            for s in steps:
                html = step_template.render(step=s)
                if sent_steps.get(s["id"]) != html:
                    sent_steps[s["id"]] = html
                    yield f"event: step\ndata: {json.dumps({'id': s['id'], 'html': html})}\n\n"
            header = header_template.render(email=email) if email else ""
            if header != sent_header:
                sent_header = header
                yield f"event: email\ndata: {json.dumps({'html': header})}\n\n"
            await asyncio.sleep(STREAM_POLL_SECONDS)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/emails/{email_id}/mark-onboarding")
def mark_onboarding(email_id: uuid.UUID, note: str = Form("")) -> RedirectResponse:
    settings = get_settings()
    with sync_sessionmaker()() as session:
        try:
            flagged.mark_onboarding(
                session,
                email_id,
                officer=settings.officer_name,
                note=note.strip() or None,
                storage=LocalStorage(settings.storage_dir),
                dispatcher=_dispatcher(),
            )
        except flagged.NotFlagged as e:
            raise HTTPException(409, str(e)) from e
    return RedirectResponse(f"/emails/{email_id}", status_code=303)


@app.post("/emails/{email_id}/mark-not-onboarding")
def mark_not_onboarding(email_id: uuid.UUID, note: str = Form("")) -> RedirectResponse:
    settings = get_settings()
    with sync_sessionmaker()() as session:
        try:
            flagged.mark_not_onboarding(
                session, email_id, officer=settings.officer_name, note=note.strip() or None
            )
        except flagged.NotFlagged as e:
            raise HTTPException(409, str(e)) from e
    return RedirectResponse(f"/emails/{email_id}", status_code=303)


@app.get("/requests/{request_id}", response_class=HTMLResponse)
def request_page(request: Request, request_id: uuid.UUID) -> HTMLResponse:
    """Basic read-only case page (P6); the full review page comes in Phase 7."""
    with sync_sessionmaker()() as session:
        case = views.request_view(session, request_id)
    if case is None:
        raise HTTPException(404, "request not found")
    return templates.TemplateResponse(request, "request.html", {"case": case})
