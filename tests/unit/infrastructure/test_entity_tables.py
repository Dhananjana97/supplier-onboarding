"""Every domain entity matches its table's columns (D-R1)."""

import dataclasses

import pytest

from onboarding.domain import entities
from onboarding.infrastructure.database import models

# Columns the database keeps for itself; entities don't carry them
DB_ONLY = {"updated_at", "search"}


@pytest.mark.parametrize("name", entities.__all__)
def test_entity_fields_match_the_table_columns(name):
    entity = getattr(entities, name)
    model = getattr(models, name)
    columns = {c.key for c in model.__table__.columns} - DB_ONLY
    fields = {f.name for f in dataclasses.fields(entity)}
    assert fields == columns
