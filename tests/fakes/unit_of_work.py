"""In-memory unit of work (D-R2, D-R6): `with uow:` works on a private copy of the stored
tables; `commit()` makes it the stored state; leaving without commit drops it. Re-enterable,
like the SQL one (each `with` starts from what is committed)."""

import copy

from tests.fakes.repositories import (
    MemoryChatRepository,
    MemoryDecisionRepository,
    MemoryDocumentRepository,
    MemoryEmailRepository,
    MemoryKnowledgeBaseRepository,
    MemoryRequestRepository,
    MemoryStepRepository,
    MemorySupplierRepository,
    MemoryVerificationRepository,
    Tables,
)


class InMemoryUnitOfWork:
    def __init__(self, store: Tables | None = None) -> None:
        self.store = store or Tables()  # the committed state
        self._work: Tables | None = None
        self.commits = 0

    def __enter__(self):
        if self._work is not None:
            raise RuntimeError("this unit of work is already open")
        self._open()
        return self

    def _open(self) -> None:
        self._work = copy.deepcopy(self.store)
        work = self._work
        self.emails = MemoryEmailRepository(work)
        self.requests = MemoryRequestRepository(work)
        self.documents = MemoryDocumentRepository(work)
        self.verification = MemoryVerificationRepository(work)
        self.decisions = MemoryDecisionRepository(work)
        self.suppliers = MemorySupplierRepository(work)
        self.knowledge = MemoryKnowledgeBaseRepository(work)
        self.steps = MemoryStepRepository(work)
        self.chat = MemoryChatRepository(work)

    def __exit__(self, *exc_info: object) -> None:
        self._work = None  # anything not committed is dropped

    def commit(self) -> None:
        if self._work is None:
            raise RuntimeError("use the unit of work inside `with uow:`")
        self.store.rows = copy.deepcopy(self._work.rows)
        self.commits += 1

    def rollback(self) -> None:
        if self._work is None:
            raise RuntimeError("use the unit of work inside `with uow:`")
        self._open()  # back to what is committed; the transaction stays open

    # reading what is committed, for assertions outside `with`
    def stored(self, entity_type: type) -> list:
        return sorted(
            self.store.table(entity_type).values(), key=lambda e: getattr(e, "created_at", 0)
        )
