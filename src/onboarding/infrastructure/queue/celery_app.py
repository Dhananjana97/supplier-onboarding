"""Celery application. RabbitMQ is the broker (T31); one shared queue in the MVP (T46)."""

from celery import Celery

from onboarding.infrastructure.config import get_settings

celery_app = Celery(
    "onboarding", broker=get_settings().broker_url, include=["onboarding.presentation.worker.tasks"]
)

celery_app.conf.update(
    # A message is acknowledged only after the task finishes, so a crashed worker's
    # message is delivered again instead of being lost.
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    # One message at a time per worker process: long LLM tasks don't hoard messages.
    worker_prefetch_multiplier=1,
    # No result backend: results live in Postgres, not in Celery.
    task_ignore_result=True,
    task_default_queue="onboarding",
    broker_connection_retry_on_startup=True,
)
