"""Celery tasks: thin wrappers that open a session and call the use cases."""

import logging
import uuid

from onboarding.application import gate
from onboarding.application.process_request import process_request as run_request
from onboarding.infrastructure.config import get_settings
from onboarding.infrastructure.database.connection import sync_sessionmaker
from onboarding.infrastructure.document_types import get_document_schemas
from onboarding.infrastructure.gate_config import get_keywords
from onboarding.infrastructure.llm.client import get_llm
from onboarding.infrastructure.queue.celery_app import celery_app
from onboarding.infrastructure.queue.celery_dispatcher import CeleryDispatcher
from onboarding.infrastructure.storage import LocalStorage

log = logging.getLogger(__name__)


@celery_app.task(name="onboarding.ping")
def ping(message: str = "ping") -> str:
    log.info("ping task received: %s", message)
    return f"pong: {message}"


@celery_app.task(name="onboarding.process_email")
def process_email(email_id: str) -> str | None:
    with sync_sessionmaker()() as session:
        status = gate.process_email(
            uuid.UUID(email_id),
            session=session,
            storage=LocalStorage(get_settings().storage_dir),
            llm=get_llm(),
            dispatcher=CeleryDispatcher(),
            keywords=get_keywords(),
        )
    log.info("email %s gated: %s", email_id, status)
    return status


@celery_app.task(name="onboarding.process_request")
def process_request(request_id: str) -> bool:
    claimed = run_request(
        uuid.UUID(request_id),
        session_factory=sync_sessionmaker(),
        storage=LocalStorage(get_settings().storage_dir),
        llm=get_llm(),
        schemas=get_document_schemas(),
    )
    log.info("request %s %s", request_id, "processed" if claimed else "already claimed, skipped")
    return claimed
