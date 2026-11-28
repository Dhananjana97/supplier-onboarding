"""Health checks for the running parts: database, RabbitMQ and Celery workers."""

from dataclasses import dataclass

from starlette.concurrency import run_in_threadpool

from onboarding.infrastructure.db import database_ok
from onboarding.worker.celery_app import celery_app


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
