"""Migrations run down and up cleanly, and the schema matches the ORM models (no drift)."""

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from onboarding.infrastructure.database import models  # noqa: F401 - registers the tables
from onboarding.infrastructure.database.connection import Base
from tests.integration.conftest import alembic_config

pytestmark = pytest.mark.integration

DOMAIN_TABLES = {
    "email",
    "onboarding_request",
    "attachment",
    "page",
    "document",
    "extracted_field",
    "check_result",
    "finding",
    "pipeline_step",
    "decision",
    "supplier",
    "kb_chunk",
    "chat_message",
}


def _tables(url: str) -> set[str]:
    engine = create_engine(url)
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_downgrade_to_base_and_upgrade_again(test_db_url):
    cfg = alembic_config(test_db_url)
    command.downgrade(cfg, "0001")
    assert not (DOMAIN_TABLES & _tables(test_db_url))
    command.upgrade(cfg, "head")
    assert DOMAIN_TABLES <= _tables(test_db_url)


def test_schema_matches_models(test_db_url):
    engine = create_engine(test_db_url)
    try:
        with engine.connect() as conn:
            diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    finally:
        engine.dispose()
    assert diff == []
