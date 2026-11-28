import uuid

from sqlalchemy import select

from onboarding.domain.entities import Decision
from onboarding.infrastructure.database import models
from onboarding.infrastructure.database.repositories._base import SqlRepository


class SqlDecisionRepository(SqlRepository):
    def for_request(self, request_id: uuid.UUID) -> list[Decision]:
        query = (
            select(models.Decision)
            .where(models.Decision.request_id == request_id)
            .order_by(models.Decision.created_at)
        )
        return self._list(Decision, query)

    def add(self, decision: Decision) -> None:
        self._add(decision)
