"""SQLAlchemy unit of work (D-R2): one session per `with` block, shared by all repositories."""

from collections.abc import Callable
from typing import Self

from sqlalchemy.orm import Session

from onboarding.infrastructure.database.repositories import (
    SqlChatRepository,
    SqlDecisionRepository,
    SqlDocumentRepository,
    SqlEmailRepository,
    SqlKnowledgeBaseRepository,
    SqlRequestRepository,
    SqlStepRepository,
    SqlSupplierRepository,
    SqlVerificationRepository,
)


class SqlAlchemyUnitOfWork:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory
        self._session: Session | None = None

    @property
    def session(self) -> Session:
        if self._session is None:
            raise RuntimeError("use the unit of work inside `with uow:`")
        return self._session

    def __enter__(self) -> Self:
        if self._session is not None:
            raise RuntimeError("this unit of work is already open")
        session = self._session = self._session_factory()
        self.emails = SqlEmailRepository(session)
        self.requests = SqlRequestRepository(session)
        self.documents = SqlDocumentRepository(session)
        self.verification = SqlVerificationRepository(session)
        self.decisions = SqlDecisionRepository(session)
        self.suppliers = SqlSupplierRepository(session)
        self.knowledge = SqlKnowledgeBaseRepository(session)
        self.steps = SqlStepRepository(session)
        self.chat = SqlChatRepository(session)
        return self

    def __exit__(self, *exc_info: object) -> None:
        try:
            self.session.rollback()  # anything not committed is dropped
        finally:
            self.session.close()
            self._session = None

    def commit(self) -> None:
        self.session.commit()

    def rollback(self) -> None:
        self.session.rollback()
