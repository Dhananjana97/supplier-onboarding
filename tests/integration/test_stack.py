"""Integration tests against the running Docker Compose stack.

Run: docker compose up -d --build && uv run pytest -m integration
"""

import os
import time

import httpx
import pytest
from sqlalchemy import create_engine, text

from onboarding.infrastructure.config import get_settings
from onboarding.infrastructure.queue.celery_app import celery_app
from onboarding.presentation.worker.tasks import ping

pytestmark = pytest.mark.integration

APP_URL = f"http://localhost:{os.environ.get('APP_PORT', '8010')}"


def test_health_endpoint_reports_all_parts_up():
    r = httpx.get(f"{APP_URL}/health", timeout=10)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["database"] and body["broker"] and body["workers"] >= 1


def test_pgvector_extension_installed():
    engine = create_engine(get_settings().database_url)
    with engine.connect() as conn:
        installed = conn.execute(
            text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
        ).scalar()
    assert installed == 1


def _ping_count() -> int:
    stats = celery_app.control.inspect(timeout=2).stats() or {}
    return sum(s.get("total", {}).get("onboarding.ping", 0) for s in stats.values())


def test_ping_task_goes_through_rabbitmq_to_a_worker():
    before = _ping_count()
    ping.delay("integration")
    deadline = time.time() + 15
    while time.time() < deadline:
        if _ping_count() > before:
            return
        time.sleep(0.5)
    pytest.fail("worker did not process the ping task within 15 s")
