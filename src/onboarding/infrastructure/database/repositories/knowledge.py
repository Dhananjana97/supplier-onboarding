from sqlalchemy import delete, select
from sqlalchemy.orm import defer

from onboarding.domain.entities import KbChunk, KbSource
from onboarding.domain.enums import KbKind
from onboarding.infrastructure.database import models
from onboarding.infrastructure.database.mappers import to_entity
from onboarding.infrastructure.database.repositories._base import SqlRepository

_NO_EMBEDDING = ("embedding",)


class SqlKnowledgeBaseRepository(SqlRepository):
    def source(self, kind: KbKind) -> KbSource | None:
        return self._get(KbSource, kind)

    def save_source(self, source: KbSource) -> None:
        if self.session.get(models.KbSource, source.kind) is None:
            self._add(source)
        else:
            self._update(source, key=source.kind)

    def replace_chunks(self, kind: KbKind, chunks: list[KbChunk]) -> None:
        self.session.execute(delete(models.KbChunk).where(models.KbChunk.kind == kind))
        for chunk in chunks:
            self._add(chunk)

    def chunks(self, kind: KbKind) -> list[KbChunk]:
        query = (
            select(models.KbChunk)
            .options(defer(models.KbChunk.embedding))
            .where(models.KbChunk.kind == kind)
            .order_by(models.KbChunk.created_at, models.KbChunk.ref)
        )
        return [to_entity(r, KbChunk, skip=_NO_EMBEDDING) for r in self.session.scalars(query)]

    def chunk(self, kind: KbKind, ref: str) -> KbChunk | None:
        row = self.session.scalar(
            select(models.KbChunk)
            .options(defer(models.KbChunk.embedding))
            .where(models.KbChunk.kind == kind, models.KbChunk.ref == ref)
        )
        return None if row is None else to_entity(row, KbChunk, skip=_NO_EMBEDDING)

    def add_chunk(self, chunk: KbChunk) -> None:
        self._add(chunk)

    def update_chunk(self, chunk: KbChunk) -> None:
        if chunk.embedding is None:
            raise ValueError("update_chunk needs the embedding")
        self._update(chunk)
