"""Queues dashboard (D-P8b): counts and newest cases per queue."""

from sqlalchemy import func, select

from onboarding.application.queries.dtos import QueueSummary
from onboarding.infrastructure.database.models import Email, OnboardingRequest
from onboarding.infrastructure.database.queries._base import SqlQueries


class SqlDashboardQueries(SqlQueries):
    def queue(self, status: str, newest: int) -> QueueSummary:
        with self._session_factory() as session:
            total = session.scalar(
                select(func.count())
                .select_from(OnboardingRequest)
                .where(OnboardingRequest.status == status)
            )
            rows = session.execute(
                select(OnboardingRequest, Email)
                .join(Email, Email.id == OnboardingRequest.email_id)
                .where(OnboardingRequest.status == status)
                .order_by(OnboardingRequest.created_at.desc())
                .limit(newest)
            ).all()
            return {
                "count": total or 0,
                "cases": [
                    {"id": r.id, "subject": e.subject or "(no subject)", "sender": e.from_address,
                     "confidence": r.confidence_score, "at": r.created_at}
                    for r, e in rows
                ],
            }  # fmt: skip

    def count(self, statuses: list[str]) -> int:
        with self._session_factory() as session:
            return (
                session.scalar(
                    select(func.count())
                    .select_from(OnboardingRequest)
                    .where(OnboardingRequest.status.in_(statuses))
                )
                or 0
            )
