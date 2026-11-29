"""Celery application. RabbitMQ is the broker (T31); one shared queue in the MVP (T46).
A task that still fails after its retries is dead-lettered to `onboarding.dlq` (T121)."""

from celery import Celery
from celery.signals import worker_init
from kombu import Exchange, Queue

from onboarding.infrastructure.config import get_settings

QUEUE = "onboarding"
DEAD_LETTER_EXCHANGE = "onboarding.dlx"
DEAD_LETTER_QUEUE = "onboarding.dlq"

# Retry policy shared by the pipeline tasks (T121): 3 retries, ~10 s / 20 s / 40 s with jitter.
MAX_RETRIES = 3
RETRY_OPTIONS = {
    "autoretry_for": (Exception,),
    "max_retries": MAX_RETRIES,
    "retry_backoff": 10,
    "retry_backoff_max": 60,
    "retry_jitter": True,
}

work_queue = Queue(
    QUEUE,
    Exchange(QUEUE, type="direct"),
    routing_key=QUEUE,
    queue_arguments={
        "x-dead-letter-exchange": DEAD_LETTER_EXCHANGE,
        "x-dead-letter-routing-key": DEAD_LETTER_QUEUE,
    },
)
# Nobody consumes the DLQ: messages wait there to be inspected in the management UI.
dead_letter_queue = Queue(
    DEAD_LETTER_QUEUE,
    Exchange(DEAD_LETTER_EXCHANGE, type="direct"),
    routing_key=DEAD_LETTER_QUEUE,
)

celery_app = Celery(
    "onboarding", broker=get_settings().broker_url, include=["onboarding.presentation.worker.tasks"]
)

celery_app.conf.update(
    # A message is acknowledged only after the task finishes, so a crashed worker's
    # message is delivered again instead of being lost.
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    # A task that fails for good is rejected (not acknowledged), so RabbitMQ dead-letters it.
    task_acks_on_failure_or_timeout=False,
    # One message at a time per worker process: long LLM tasks don't hoard messages.
    worker_prefetch_multiplier=1,
    # No result backend: results live in Postgres, not in Celery.
    task_ignore_result=True,
    task_queues=(work_queue,),
    task_default_queue=QUEUE,
    task_default_exchange=QUEUE,
    task_default_routing_key=QUEUE,
    broker_connection_retry_on_startup=True,
)


@worker_init.connect
def declare_dead_letter_queue(**_) -> None:
    """The worker only consumes the work queue, so declare the DLQ (and its exchange) here."""
    with celery_app.connection_for_write() as conn:
        dead_letter_queue(conn.default_channel).declare()
