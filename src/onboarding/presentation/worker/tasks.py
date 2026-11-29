"""Celery tasks: thin wrappers that open a session and call the use cases."""

import logging
import uuid

from onboarding.application.use_cases import gate_email
from onboarding.application.use_cases.process_request import process_request as run_request
from onboarding.infrastructure.queue.celery_app import RETRY_OPTIONS, celery_app
from onboarding.presentation import bootstrap

log = logging.getLogger(__name__)


@celery_app.task(name="onboarding.ping")
def ping(message: str = "ping") -> str:
    log.info("ping task received: %s", message)
    return f"pong: {message}"


def _final_attempt(task) -> bool:
    return task.request.retries >= task.max_retries


@celery_app.task(name="onboarding.process_email", bind=True, **RETRY_OPTIONS)
def process_email(self, email_id: str) -> str | None:
    deps = bootstrap.pipeline()
    status = gate_email.process_email(
        uuid.UUID(email_id),
        uow=deps.uow_factory(),
        storage=bootstrap.storage(),
        llm=deps.llm,
        dispatcher=bootstrap.dispatcher(),
        keywords=deps.keywords,
        parse_email=deps.parse_email,
        final_attempt=_final_attempt(self),
    )
    log.info("email %s gated: %s", email_id, status)
    return status


@celery_app.task(name="onboarding.process_request", bind=True, **RETRY_OPTIONS)
def process_request(self, request_id: str) -> bool:
    deps = bootstrap.pipeline()
    claimed = run_request(
        uuid.UUID(request_id),
        uow_factory=deps.uow_factory,
        storage=bootstrap.storage(),
        llm=deps.llm,
        schemas=deps.schemas,
        read_file=deps.read_file,
        rules=deps.rules,
        confidence_rules=deps.confidence_rules,
        embedder=deps.embedder,
        search=deps.search,
        final_attempt=_final_attempt(self),
    )
    log.info("request %s %s", request_id, "processed" if claimed else "already claimed, skipped")
    return claimed
