import uuid

from sqlalchemy import func, select

from onboarding.domain.entities import Supplier
from onboarding.infrastructure.database import models
from onboarding.infrastructure.database.repositories._base import SqlRepository


class SqlSupplierRepository(SqlRepository):
    def get(self, supplier_id: uuid.UUID) -> Supplier | None:
        return self._get(Supplier, supplier_id)

    def all(self) -> list[Supplier]:
        query = select(models.Supplier).order_by(models.Supplier.name, models.Supplier.id)
        return self._list(Supplier, query)

    def count(self) -> int:
        return self.session.scalar(select(func.count()).select_from(models.Supplier)) or 0

    def add(self, supplier: Supplier) -> None:
        self._add(supplier)

    def update(self, supplier: Supplier) -> None:
        self._update(supplier)
