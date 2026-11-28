import uuid

from sqlalchemy import select

from onboarding.domain.entities import CheckResult, Finding
from onboarding.infrastructure.database import models
from onboarding.infrastructure.database.repositories._base import SqlRepository


class SqlVerificationRepository(SqlRepository):
    def checks(self, request_id: uuid.UUID) -> list[CheckResult]:
        query = (
            select(models.CheckResult)
            .where(models.CheckResult.request_id == request_id)
            .order_by(models.CheckResult.created_at)
        )
        return self._list(CheckResult, query)

    def add_check(self, check: CheckResult) -> None:
        self._add(check)

    def findings(self, request_id: uuid.UUID) -> list[Finding]:
        query = (
            select(models.Finding)
            .where(models.Finding.request_id == request_id)
            .order_by(models.Finding.created_at)
        )
        return self._list(Finding, query)

    def add_finding(self, finding: Finding) -> None:
        self._add(finding)
