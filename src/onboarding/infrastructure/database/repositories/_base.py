"""Shared add / update / get for the SQLAlchemy repositories."""

from typing import Any, TypeVar

from sqlalchemy import Select
from sqlalchemy.orm import Session

from onboarding.infrastructure.database.mappers import MODEL_FOR, apply, to_entity, to_row

E = TypeVar("E")


class SqlRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def _get(self, entity_cls: type[E], key: Any) -> E | None:
        row = self.session.get(MODEL_FOR[entity_cls], key)
        return None if row is None else to_entity(row, entity_cls)

    def _list(self, entity_cls: type[E], query: Select) -> list[E]:
        return [to_entity(row, entity_cls) for row in self.session.scalars(query)]

    def _add(self, entity: Any) -> None:
        self.session.add(to_row(entity))

    def _update(self, entity: Any, key: Any = None) -> None:
        row = self.session.get(MODEL_FOR[type(entity)], entity.id if key is None else key)
        if row is None:
            raise LookupError(f"{type(entity).__name__} {key or entity.id} is not stored")
        apply(entity, row)
