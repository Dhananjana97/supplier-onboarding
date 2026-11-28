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
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from onboarding.application import flagged
from onboarding.infrastructure.config import get_settings
from onboarding.infrastructure.db import sync_sessionmaker
from onboarding.infrastructure.storage import LocalStorage
from onboarding.web import views
from onboarding.web.health import check_health

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
templates.env.filters["tone"] = views.tone
templates.env.filters["label"] = views.label
app = FastAPI(title="Supplier Onboarding Agent")
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")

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
    """System page (D-P8j): health, RabbitMQ queue depth, active Celery workers."""
    from onboarding.web.health import queue_depths, worker_details

    settings = get_settings()
    queues = await run_in_threadpool(queue_depths, settings.rabbitmq_api_url, settings.broker_url)
    workers = await run_in_threadpool(worker_details)
    return templates.TemplateResponse(
        request, "status.html",
        {"health": await check_health(), "queues": queues, "workers": workers, "nav": "status"},
    )  # fmt: skip


@app.get("/nav/counts", response_class=HTMLResponse)
def nav_counts(request: Request) -> HTMLResponse:
    """Live counts in the top bar (P5), polled every 5 s."""
    with sync_sessionmaker()() as session:
        counts = views.nav_counts(session)
    return templates.TemplateResponse(request, "_counts.html", {"counts": counts})


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request) -> HTMLResponse:
    """Queues dashboard, the officer's home page (D-P8b)."""
    with sync_sessionmaker()() as session:
        data = views.dashboard(session)
    return templates.TemplateResponse(request, "dashboard.html", {"d": data, "nav": "queues"})


def _filters(status: str | None, queue: str | None) -> tuple[str | None, str | None]:
    return (
        status if status in views.EMAIL_FILTERS else None,
        queue if queue in views.QUEUE_FILTERS else None,
    )


@app.get("/inbox", response_class=HTMLResponse)
def inbox(request: Request, status: str | None = None, queue: str | None = None) -> HTMLResponse:
    status, queue = _filters(status, queue)
    with sync_sessionmaker()() as session:
        rows = views.inbox_rows(session, status=status, queue=queue)
    return templates.TemplateResponse(
        request, "inbox.html",
        {"rows": rows, "status": status, "queue": queue, "nav": "inbox",
         "email_filters": views.EMAIL_FILTERS, "queue_filters": views.QUEUE_FILTERS},
    )  # fmt: skip


@app.get("/inbox/rows", response_class=HTMLResponse)
def inbox_rows(
    request: Request, status: str | None = None, queue: str | None = None
) -> HTMLResponse:
    """HTMX partial, polled every 2 s (D-P3j); keeps the filter (D-P8i)."""
    status, queue = _filters(status, queue)
    with sync_sessionmaker()() as session:
        rows = views.inbox_rows(session, status=status, queue=queue)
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
    return templates.TemplateResponse(
        request, "email.html", {"email": email, "stages": views.timeline(steps), "nav": "inbox"}
    )


def _snapshot(email_id: uuid.UUID) -> tuple[dict, list[dict]]:
    with sync_sessionmaker()() as session:
        email = views.email_view(session, email_id) or {}
        steps = [views.step_view(s) for s in views.all_steps(session, email_id)]
    return email, steps


@app.get("/emails/{email_id}/stream")
async def email_stream(request: Request, email_id: uuid.UUID) -> StreamingResponse:
    """Server-sent events: the timeline (four stages, D-P8h) and the email header, each sent
    again whenever it changes."""
    timeline_template = templates.get_template("_timeline.html")
    header_template = templates.get_template("_email_status.html")

    async def events() -> AsyncIterator[str]:
        sent_timeline = sent_header = ""
        while not await request.is_disconnected():
            email, steps = await run_in_threadpool(_snapshot, email_id)
            html = timeline_template.render(stages=views.timeline(steps))
            if html != sent_timeline:
                sent_timeline = html
                yield f"event: timeline\ndata: {json.dumps({'html': html})}\n\n"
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
def request_page(request: Request, request_id: uuid.UUID, error: str | None = None) -> HTMLResponse:
    """Full case page (P5): header, documents and fields with corrections, checks, findings by
    risk category, decision log, review actions and the case chat."""
    with sync_sessionmaker()() as session:
        case = views.request_view(session, request_id)
    if case is None:
        raise HTTPException(404, "request not found")
    return templates.TemplateResponse(
        request, "request.html", {"case": case, "error": error, "nav": "queues"}
    )


# ── review actions (Phase 7) ────────────────────────────────────────────────────


def _back(request_id: uuid.UUID, error: str | None = None) -> RedirectResponse:
    url = f"/requests/{request_id}"
    if error:
        from urllib.parse import quote

        url += f"?error={quote(error)}"
    return RedirectResponse(url, status_code=303)


@app.post("/requests/{request_id}/approve")
def approve_request(request_id: uuid.UUID, note: str = Form("")) -> RedirectResponse:
    from onboarding.application import review
    from onboarding.infrastructure.llm.embeddings import get_embedder

    with sync_sessionmaker()() as session:
        try:
            review.approve(
                session, request_id, officer=get_settings().officer_name,
                note=note.strip() or None, embedder=get_embedder(),
            )  # fmt: skip
        except review.ReviewError as e:
            return _back(request_id, str(e))
    return _back(request_id)


@app.post("/requests/{request_id}/reject")
def reject_request(request_id: uuid.UUID, note: str = Form("")) -> RedirectResponse:
    from onboarding.application import review

    with sync_sessionmaker()() as session:
        try:
            review.reject(
                session, request_id, officer=get_settings().officer_name, note=note.strip() or None
            )
        except review.ReviewError as e:
            return _back(request_id, str(e))
    return _back(request_id)


@app.post("/requests/{request_id}/fields/{field_id}/correct")
def correct_request_field(
    request_id: uuid.UUID, field_id: uuid.UUID, value: str = Form(""), note: str = Form("")
) -> RedirectResponse:
    from onboarding.application import review

    with sync_sessionmaker()() as session:
        try:
            review.correct_field(
                session, request_id, field_id, officer=get_settings().officer_name, value=value,
                note=note.strip() or None,
            )  # fmt: skip
        except review.ReviewError as e:
            return _back(request_id, str(e))
    return _back(request_id)


# ── case chat (Phase 7, D-P7h) ──────────────────────────────────────────────────


@app.post("/requests/{request_id}/chat")
def chat_ask(request_id: uuid.UUID, question: str = Form("")) -> JSONResponse:
    from onboarding.application import chat

    with sync_sessionmaker()() as session:
        try:
            message_id = chat.ask(session, request_id, question)
        except chat.ChatError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
    return JSONResponse({"message_id": str(message_id)})


@app.get("/requests/{request_id}/chat/{message_id}/stream")
async def chat_stream(request_id: uuid.UUID, message_id: uuid.UUID) -> StreamingResponse:
    """SSE: `tool` events, `text` chunks, then `done` (rendered answer) or `error`."""
    from starlette.concurrency import iterate_in_threadpool

    from onboarding.application import chat
    from onboarding.infrastructure.llm.client import get_llm
    from onboarding.infrastructure.llm.embeddings import get_embedder

    def events():
        with sync_sessionmaker()() as session:
            for event in chat.answer(
                session, request_id, message_id, llm=get_llm(), embedder=get_embedder()
            ):
                if event["type"] == "done":
                    event = {
                        **event,
                        "html": views.render_answer(event["content"], event["citations"]),
                    }
                yield f"event: {event['type']}\ndata: {json.dumps(event, default=str)}\n\n"

    return StreamingResponse(
        iterate_in_threadpool(events()),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
