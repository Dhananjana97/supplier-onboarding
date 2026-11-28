import uuid

from sqlalchemy import select

from onboarding.domain.entities import PipelineStep
from onboarding.infrastructure.database import models
from onboarding.infrastructure.database.repositories._base import SqlRepository


class SqlStepRepository(SqlRepository):
    def get(self, step_id: uuid.UUID) -> PipelineStep | None:
        return self._get(PipelineStep, step_id)

    def for_email(self, email_id: uuid.UUID) -> list[PipelineStep]:
        query = (
            select(models.PipelineStep)
            .where(models.PipelineStep.email_id == email_id)
            .order_by(models.PipelineStep.started_at, models.PipelineStep.created_at)
        )
        return self._list(PipelineStep, query)

    def add(self, step: PipelineStep) -> None:
        self._add(step)

    def update(self, step: PipelineStep) -> None:
        self._update(step)
