"""The unit-of-work contract (D-R2): one transaction shared by every repository.

    with uow:
        request = uow.requests.get(request_id)
        request.status = RequestStatus.APPROVED
        uow.requests.update(request)
        uow.commit()

Leaving the block without `commit()` rolls back. A unit of work can be entered again after it
exits; each `with` starts a new transaction.
"""

from typing import Protocol, Self

from onboarding.domain.interfaces.repositories import (
    ChatRepository,
    DecisionRepository,
    DocumentRepository,
    EmailRepository,
    KnowledgeBaseRepository,
    RequestRepository,
    StepRepository,
    SupplierRepository,
    VerificationRepository,
)


class UnitOfWork(Protocol):
    emails: EmailRepository
    requests: RequestRepository
    documents: DocumentRepository
    verification: VerificationRepository
    decisions: DecisionRepository
    suppliers: SupplierRepository
    knowledge: KnowledgeBaseRepository
    steps: StepRepository
    chat: ChatRepository

    def __enter__(self) -> Self: ...

    def __exit__(self, *exc_info: object) -> None: ...

    def commit(self) -> None: ...

    def rollback(self) -> None: ...
