"""Sends queue messages through Celery (the Dispatcher the use cases are given)."""

import uuid

from onboarding.infrastructure.queue.celery_app import celery_app


class CeleryDispatcher:
    def process_email(self, email_id: uuid.UUID) -> None:
        celery_app.send_task("onboarding.process_email", args=[str(email_id)])

    def process_request(self, request_id: uuid.UUID) -> None:
        celery_app.send_task("onboarding.process_request", args=[str(request_id)])
