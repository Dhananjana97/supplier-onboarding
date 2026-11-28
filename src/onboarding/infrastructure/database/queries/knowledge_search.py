"""Hybrid search over the knowledge base: pgvector cosine distance and Postgres full text
(D-P5a, D-P5a3)."""

import uuid
from collections.abc import Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from onboarding.application.queries.dtos import ChunkText
from onboarding.domain.enums import KbKind
from onboarding.infrastructure.database.models import KbChunk


class SqlKnowledgeSearch:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def nearest(self, kind: KbKind, vector: list[float], limit: int) -> list[uuid.UUID]:
        with self._session_factory() as session:
            return list(
                session.scalars(
                    select(KbChunk.id)
                    .where(KbChunk.kind == kind)
                    .order_by(KbChunk.embedding.cosine_distance(vector))
                    .limit(limit)
                )
            )

    def matching(self, kind: KbKind, terms: list[str], limit: int) -> list[uuid.UUID]:
        if not terms:
            return []
        tsquery = func.to_tsquery("simple", " | ".join(terms))
        with self._session_factory() as session:
            return list(
                session.scalars(
                    select(KbChunk.id)
                    .where(KbChunk.kind == kind, KbChunk.search.op("@@")(tsquery))
                    .order_by(func.ts_rank(KbChunk.search, tsquery).desc())
                    .limit(limit)
                )
            )

    def chunks(self, ids: list[uuid.UUID]) -> dict[uuid.UUID, ChunkText]:
        with self._session_factory() as session:
            rows = session.execute(
                select(KbChunk.id, KbChunk.ref, KbChunk.title, KbChunk.text).where(
                    KbChunk.id.in_(ids)
                )
            )
            return {r.id: ChunkText(r.id, r.ref, r.title, r.text) for r in rows}
