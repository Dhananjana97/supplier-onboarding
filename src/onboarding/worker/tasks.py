"""Celery tasks. Phase 1 only has `ping`; the pipeline tasks arrive in Phase 3."""

import logging

from onboarding.worker.celery_app import celery_app

log = logging.getLogger(__name__)


@celery_app.task(name="onboarding.ping")
def ping(message: str = "ping") -> str:
    log.info("ping task received: %s", message)
    return f"pong: {message}"
