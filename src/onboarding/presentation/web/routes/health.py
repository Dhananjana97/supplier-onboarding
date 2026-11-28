"""`/health` and the system page `/status` (D-P8j). The probes are in infrastructure/health.py,
reached through the composition root."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.concurrency import run_in_threadpool

from onboarding.infrastructure.config import get_settings
from onboarding.presentation import bootstrap
from onboarding.presentation.web.dependencies import templates

router = APIRouter()


async def check_health():
    return await bootstrap.health_probes().check_health()


def queue_depths(api_url: str, broker_url: str):
    return bootstrap.health_probes().queue_depths(api_url, broker_url)


def worker_details():
    return bootstrap.health_probes().worker_details()


# ── routes ──────────────────────────────────────────────────────────────────────


@router.get("/health")
async def health() -> JSONResponse:
    h = await check_health()
    body = {"ok": h.ok, "database": h.database, "broker": h.broker, "workers": h.workers}
    return JSONResponse(body, status_code=200 if h.ok else 503)


@router.get("/status", response_class=HTMLResponse)
async def status(request: Request) -> HTMLResponse:
    """System page (D-P8j): health, RabbitMQ queue depth, active Celery workers."""
    settings = get_settings()
    queues = await run_in_threadpool(queue_depths, settings.rabbitmq_api_url, settings.broker_url)
    workers = await run_in_threadpool(worker_details)
    return templates.TemplateResponse(
        request, "status.html",
        {"health": await check_health(), "queues": queues, "workers": workers, "nav": "status"},
    )  # fmt: skip
