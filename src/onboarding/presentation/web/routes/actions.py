"""Officer actions (POST): decide a flagged email, approve / reject / correct a case, ask in chat."""

import uuid
from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException
from fastapi.responses import JSONResponse, RedirectResponse

from onboarding.application import chat, flagged, review
from onboarding.infrastructure.config import get_settings
from onboarding.infrastructure.storage import LocalStorage
from onboarding.presentation.web import dependencies

router = APIRouter()


# ── flagged emails (Phase 3) ────────────────────────────────────────────────────


@router.post("/emails/{email_id}/mark-onboarding")
def mark_onboarding(email_id: uuid.UUID, note: str = Form("")) -> RedirectResponse:
    settings = get_settings()
    with dependencies.session_factory()() as session:
        try:
            flagged.mark_onboarding(
                session,
                email_id,
                officer=settings.officer_name,
                note=note.strip() or None,
                storage=LocalStorage(settings.storage_dir),
                dispatcher=dependencies.dispatcher(),
            )
        except flagged.NotFlagged as e:
            raise HTTPException(409, str(e)) from e
    return RedirectResponse(f"/emails/{email_id}", status_code=303)


@router.post("/emails/{email_id}/mark-not-onboarding")
def mark_not_onboarding(email_id: uuid.UUID, note: str = Form("")) -> RedirectResponse:
    settings = get_settings()
    with dependencies.session_factory()() as session:
        try:
            flagged.mark_not_onboarding(
                session, email_id, officer=settings.officer_name, note=note.strip() or None
            )
        except flagged.NotFlagged as e:
            raise HTTPException(409, str(e)) from e
    return RedirectResponse(f"/emails/{email_id}", status_code=303)


# ── review actions (Phase 7) ────────────────────────────────────────────────────


def _back(request_id: uuid.UUID, error: str | None = None) -> RedirectResponse:
    url = f"/requests/{request_id}"
    if error:
        url += f"?error={quote(error)}"
    return RedirectResponse(url, status_code=303)


@router.post("/requests/{request_id}/approve")
def approve_request(request_id: uuid.UUID, note: str = Form("")) -> RedirectResponse:
    from onboarding.infrastructure.llm.embeddings import get_embedder

    with dependencies.session_factory()() as session:
        try:
            review.approve(
                session, request_id, officer=get_settings().officer_name,
                note=note.strip() or None, embedder=get_embedder(),
            )  # fmt: skip
        except review.ReviewError as e:
            return _back(request_id, str(e))
    return _back(request_id)


@router.post("/requests/{request_id}/reject")
def reject_request(request_id: uuid.UUID, note: str = Form("")) -> RedirectResponse:
    with dependencies.session_factory()() as session:
        try:
            review.reject(
                session, request_id, officer=get_settings().officer_name, note=note.strip() or None
            )
        except review.ReviewError as e:
            return _back(request_id, str(e))
    return _back(request_id)


@router.post("/requests/{request_id}/fields/{field_id}/correct")
def correct_request_field(
    request_id: uuid.UUID, field_id: uuid.UUID, value: str = Form(""), note: str = Form("")
) -> RedirectResponse:
    with dependencies.session_factory()() as session:
        try:
            review.correct_field(
                session, request_id, field_id, officer=get_settings().officer_name, value=value,
                note=note.strip() or None,
            )  # fmt: skip
        except review.ReviewError as e:
            return _back(request_id, str(e))
    return _back(request_id)


# ── case chat (Phase 7, D-P7h): the question; the answer streams from routes/streams.py ──


@router.post("/requests/{request_id}/chat")
def chat_ask(request_id: uuid.UUID, question: str = Form("")) -> JSONResponse:
    with dependencies.session_factory()() as session:
        try:
            message_id = chat.ask(session, request_id, question)
        except chat.ChatError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
    return JSONResponse({"message_id": str(message_id)})
