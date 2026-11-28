"""Health of the running parts (database, RabbitMQ, Celery workers): `/health` and the system
page `/status` (D-P8j)."""

from dataclasses import dataclass

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.concurrency import run_in_threadpool

from onboarding.infrastructure.config import get_settings
from onboarding.infrastructure.database.connection import database_ok
from onboarding.infrastructure.queue.celery_app import celery_app
from onboarding.presentation.web.dependencies import templates

router = APIRouter()


@dataclass
class Health:
    database: bool
    broker: bool
    workers: int

    @property
    def ok(self) -> bool:
        return self.database and self.broker and self.workers > 0


def _broker_ok() -> bool:
    try:
        with celery_app.connection_for_write() as conn:
            conn.ensure_connection(max_retries=1, timeout=2)
        return True
    except Exception:  # noqa: BLE001 - a health check reports any failure as "down"
        return False


def _worker_count() -> int:
    try:
        return len(celery_app.control.ping(timeout=1.0) or [])
    except Exception:  # noqa: BLE001 - a health check reports any failure as "down"
        return 0


async def check_health() -> Health:
    broker = await run_in_threadpool(_broker_ok)
    workers = await run_in_threadpool(_worker_count) if broker else 0
    return Health(database=await database_ok(), broker=broker, workers=workers)


# ── system page (D-P8j): queue depth and workers ────────────────────────────────


def queue_depths(api_url: str, broker_url: str, timeout: float = 2.0) -> list[dict] | None:
    """RabbitMQ management API → [{name, messages, ready, unacked, consumers}], or None if down."""
    from urllib.parse import urlparse

    import httpx

    parsed = urlparse(broker_url)
    auth = (parsed.username or "guest", parsed.password or "guest")
    try:
        response = httpx.get(f"{api_url.rstrip('/')}/api/queues", auth=auth, timeout=timeout)
        response.raise_for_status()
    except Exception:  # noqa: BLE001 - the page shows "not reachable" instead
        return None
    return [
        {
            "name": q.get("name"),
            "messages": q.get("messages", 0),
            "ready": q.get("messages_ready", 0),
            "unacked": q.get("messages_unacknowledged", 0),
            "consumers": q.get("consumers", 0),
        }
        for q in response.json()
        if not str(q.get("name", "")).startswith(("celery@", "celeryev", "amq."))
        and "pidbox" not in str(q.get("name", ""))
    ]


def worker_details(timeout: float = 1.5) -> list[dict] | None:
    """Celery inspect → [{name, concurrency, active, processed}], or None if unreachable."""
    try:
        inspect = celery_app.control.inspect(timeout=timeout)
        stats = inspect.stats() or {}
        active = inspect.active() or {}
    except Exception:  # noqa: BLE001
        return None
    return [
        {
            "name": name,
            "concurrency": (s.get("pool") or {}).get("max-concurrency"),
            "active": len(active.get(name, [])),
            "processed": sum((s.get("total") or {}).values()),
        }
        for name, s in sorted(stats.items())
    ]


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
