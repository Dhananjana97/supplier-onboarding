"""ORM rows ↔ domain entities (D-R1).

Every entity field has a column of the same name (checked by `tests/test_entities.py`), so one
field-by-field copy serves all of them. JSON values (lists, dicts) are deep-copied both ways:
an entity never shares a mutable value with a row, so a change made in place is only saved
through `update()`, and SQLAlchemy always sees a new value when it is.
"""

import copy
import dataclasses
from typing import Any

from onboarding.domain import entities
from onboarding.infrastructure.database import models

MODEL_FOR: dict[type, type[models.Base]] = {
    entities.Email: models.Email,
    entities.OnboardingRequest: models.OnboardingRequest,
    entities.Attachment: models.Attachment,
    entities.Page: models.Page,
    entities.Document: models.Document,
    entities.ExtractedField: models.ExtractedField,
    entities.CheckResult: models.CheckResult,
    entities.Finding: models.Finding,
    entities.Decision: models.Decision,
    entities.Supplier: models.Supplier,
    entities.KbChunk: models.KbChunk,
    entities.KbSource: models.KbSource,
    entities.PipelineStep: models.PipelineStep,
    entities.ChatMessage: models.ChatMessage,
}


def _copy(value: Any) -> Any:
    return copy.deepcopy(value) if isinstance(value, (list, dict)) else value


def _names(entity_cls: type) -> list[str]:
    return [f.name for f in dataclasses.fields(entity_cls)]


def to_entity[E](row: models.Base, entity_cls: type[E], *, skip: tuple[str, ...] = ()) -> E:
    """`skip`: fields left at None without reading them (e.g. a deferred embedding)."""
    values = {
        name: None if name in skip else _copy(getattr(row, name)) for name in _names(entity_cls)
    }
    if entity_cls is entities.KbChunk and values["embedding"] is not None:
        values["embedding"] = [float(x) for x in values["embedding"]]  # pgvector gives an array
    return entity_cls(**values)


def to_row(entity: Any) -> models.Base:
    """A new ORM row for an entity that is not stored yet."""
    model = MODEL_FOR[type(entity)]
    return model(**{name: _copy(getattr(entity, name)) for name in _names(type(entity))})


def apply(entity: Any, row: models.Base) -> None:
    """Copies the entity's values onto its stored row (ids and creation time never change)."""
    for name in _names(type(entity)):
        if name in ("id", "created_at"):
            continue
        setattr(row, name, _copy(getattr(entity, name)))
