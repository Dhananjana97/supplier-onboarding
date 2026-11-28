"""Celery tasks: thin wrappers that open a session and call the use cases."""

import logging
import uuid

from onboarding.application import gate, requests
from onboarding.infrastructure.config import get_settings
from onboarding.infrastructure.db import sync_sessionmaker
from onboarding.infrastructure.gate_config import get_keywords
from onboarding.infrastructure.llm.client import get_llm
from onboarding.infrastructure.storage import LocalStorage
from onboarding.worker.celery_app import celery_app
from onboarding.worker.dispatch import CeleryDispatcher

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
    with sync_sessionmaker()() as session:
        claimed = requests.process_request(session, uuid.UUID(request_id))
    log.info("request %s %s", request_id, "processed" if claimed else "already claimed, skipped")
    return claimed
