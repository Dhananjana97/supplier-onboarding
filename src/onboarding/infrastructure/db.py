"""Database engines and sessions.

The web app uses the async engine; Celery workers (synchronous) use the sync engine.
Both use the psycopg 3 driver, so one DATABASE_URL serves both.
"""

from collections.abc import AsyncIterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from onboarding.infrastructure.config import get_settings


class Base(DeclarativeBase):
    """Base class for all ORM models (tables are added once the data model is approved)."""


@lru_cache
def async_engine() -> AsyncEngine:
    return create_async_engine(get_settings().database_url, pool_pre_ping=True)


@lru_cache
def sync_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True)


@lru_cache
def _async_sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(async_engine(), expire_on_commit=False)


@lru_cache
def sync_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(sync_engine(), expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one session per request."""
    async with _async_sessionmaker()() as session:
        yield session


async def database_ok() -> bool:
    try:
        async with async_engine().connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001 - a health check reports any failure as "down"
        return False
