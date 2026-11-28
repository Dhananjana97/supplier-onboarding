"""Inbox list and the live counts in the top bar."""

from sqlalchemy import func, select

from onboarding.application.queries.dtos import InboxRow, NavCounts
from onboarding.infrastructure.database.models import Email, OnboardingRequest
from onboarding.infrastructure.database.queries._base import SqlQueries


class SqlInboxQueries(SqlQueries):
    def rows(
        self, *, limit: int = 200, status: str | None = None, queue: str | None = None
    ) -> list[InboxRow]:
        query = select(Email, OnboardingRequest).outerjoin(
            OnboardingRequest, OnboardingRequest.email_id == Email.id
        )
        if status:
            query = query.where(Email.status == status)
        if queue:
            query = query.where(OnboardingRequest.status == queue)
        with self._session_factory() as session:
            rows = session.execute(query.order_by(Email.created_at.desc()).limit(limit)).all()
            return [
                {
                    "id": e.id,
                    "received_at": e.received_at or e.created_at,
                    "sender": e.from_address,
                    "subject": e.subject or "(no subject)",
                    "status": e.status.value,
                    "reason": e.status_reason,
                    "gate_method": e.gate_method.value if e.gate_method else None,
                    "request_status": r.status.value if r else None,
                    "request_id": r.id if r else None,
                    "confidence": r.confidence_score if r else None,
                }
                for e, r in rows
            ]

    def nav_counts(self) -> NavCounts:
        with self._session_factory() as session:

            def count(q) -> int:
                return session.scalar(select(func.count()).select_from(q.subquery())) or 0

            return {
                "needs_attention": count(
                    select(OnboardingRequest.id).where(
                        OnboardingRequest.status == "needs_attention"
                    )
                ),
                "high_risk": count(
                    select(OnboardingRequest.id).where(OnboardingRequest.status == "high_risk")
                ),
                "flagged": count(select(Email.id).where(Email.status == "flagged")),
            }
