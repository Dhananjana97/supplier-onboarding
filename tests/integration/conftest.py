"""Database fixtures for integration tests.

The tests use their own database (`<main db name>_test`) on the Compose Postgres, so they never
touch the data the running app uses. It is created if missing and migrated to head once per run.
Each test gets a session inside a transaction that is rolled back afterwards.
"""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from onboarding.infrastructure.config import get_settings
from onboarding.infrastructure.database.queries.knowledge_search import SqlKnowledgeSearch
from onboarding.infrastructure.database.unit_of_work import SqlAlchemyUnitOfWork

ROOT = Path(__file__).resolve().parents[2]


def _test_url() -> str:
    url = make_url(get_settings().database_url)
    return url.set(database=f"{url.database}_test").render_as_string(hide_password=False)


def alembic_config(url: str) -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


@pytest.fixture(scope="session")
def test_db_url() -> str:
    url = _test_url()
    name = make_url(url).database
    admin = create_engine(get_settings().database_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": name}
        ).scalar()
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{name}"'))
    admin.dispose()
    command.upgrade(alembic_config(url), "head")
    return url


@pytest.fixture(scope="session")
def test_engine(test_db_url) -> Engine:
    engine = create_engine(test_db_url)
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(test_engine) -> Session:
    """A session whose work is rolled back when the test ends (commits become savepoints)."""
    with test_engine.connect() as conn:
        outer = conn.begin()
        session = Session(bind=conn, join_transaction_mode="create_savepoint")
        try:
            yield session
        finally:
            session.close()
            outer.rollback()


class SharedSessionUnitOfWork(SqlAlchemyUnitOfWork):
    """A unit of work on the test's own session, so a test reads what a use case wrote without
    a second session. Entering commits whatever the test left open (so a rollback inside never
    reaches back past it); leaving rolls back what was not committed but keeps the session open.
    The real one (a new session per `with`) is tested in test_repositories.py."""

    def __init__(self, session: Session) -> None:
        super().__init__(lambda: session)

    def __enter__(self):
        session = self._session_factory()
        if session.in_transaction():  # start clean, like the fresh session of the real one
            session.commit()
        return super().__enter__()

    def __exit__(self, *exc_info: object) -> None:
        try:
            self.session.rollback()
        finally:
            self._session = None


@pytest.fixture
def sessions(db_session):
    """New sessions on the test's connection and transaction (rolled back after the test)."""
    conn = db_session.connection()
    return lambda: Session(bind=conn, join_transaction_mode="create_savepoint")


@pytest.fixture
def uow(db_session) -> SharedSessionUnitOfWork:
    return SharedSessionUnitOfWork(db_session)


@pytest.fixture
def uow_factory(sessions):
    """One real unit of work per call, each with its own session (as process_request uses)."""
    return lambda: SqlAlchemyUnitOfWork(sessions)


@pytest.fixture
def search(sessions) -> SqlKnowledgeSearch:
    return SqlKnowledgeSearch(sessions)


def pipeline_kwargs(uow_factory, search, embedder) -> dict:
    """What process_request needs besides the request, storage, LLM and schemas — the same
    policy and confidence rules the app loads from config/."""
    from onboarding.infrastructure.kb_sources import get_confidence_rules, get_policy_rules
    from onboarding.infrastructure.readers import read_file

    return {
        "uow_factory": uow_factory,
        "read_file": read_file,
        "rules": get_policy_rules(),
        "confidence_rules": get_confidence_rules(),
        "embedder": embedder,
        "search": search,
    }
