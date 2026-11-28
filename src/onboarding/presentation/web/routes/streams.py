"""Server-sent events: the email live view (T48) and the streamed case chat answer (D-P7h)."""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import iterate_in_threadpool, run_in_threadpool

from onboarding.application import chat
from onboarding.presentation.web import dependencies, views
from onboarding.presentation.web.dependencies import templates

router = APIRouter()

STREAM_POLL_SECONDS = 1.0  # T48
SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def snapshot(email_id: uuid.UUID) -> tuple[dict, list[dict]]:
    with dependencies.session_factory()() as session:
        email = views.email_view(session, email_id) or {}
        steps = [views.step_view(s) for s in views.all_steps(session, email_id)]
    return email, steps


@router.get("/emails/{email_id}/stream")
async def email_stream(request: Request, email_id: uuid.UUID) -> StreamingResponse:
    """The timeline (four stages, D-P8h) and the email header, each sent again whenever it
    changes."""
    timeline_template = templates.get_template("_timeline.html")
    header_template = templates.get_template("_email_status.html")

    async def events() -> AsyncIterator[str]:
        sent_timeline = sent_header = ""
        while not await request.is_disconnected():
            email, steps = await run_in_threadpool(snapshot, email_id)
            html = timeline_template.render(stages=views.timeline(steps))
            if html != sent_timeline:
                sent_timeline = html
                yield f"event: timeline\ndata: {json.dumps({'html': html})}\n\n"
            header = header_template.render(email=email) if email else ""
            if header != sent_header:
                sent_header = header
                yield f"event: email\ndata: {json.dumps({'html': header})}\n\n"
            await asyncio.sleep(STREAM_POLL_SECONDS)

    return StreamingResponse(events(), media_type="text/event-stream", headers=SSE_HEADERS)


@router.get("/requests/{request_id}/chat/{message_id}/stream")
async def chat_stream(request_id: uuid.UUID, message_id: uuid.UUID) -> StreamingResponse:
    """`tool` events, `text` chunks, then `done` (rendered answer) or `error`."""
    from onboarding.infrastructure.llm.client import get_llm
    from onboarding.infrastructure.llm.embeddings import get_embedder

    def events():
        with dependencies.session_factory()() as session:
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
        iterate_in_threadpool(events()), media_type="text/event-stream", headers=SSE_HEADERS
    )
