"""SQLAlchemy implementations of the repository interfaces (`domain/interfaces/repositories.py`).
Each takes the unit of work's session; none of them commits."""

from onboarding.infrastructure.database.repositories.chat import SqlChatRepository
from onboarding.infrastructure.database.repositories.decisions import SqlDecisionRepository
from onboarding.infrastructure.database.repositories.documents import SqlDocumentRepository
from onboarding.infrastructure.database.repositories.emails import SqlEmailRepository
from onboarding.infrastructure.database.repositories.knowledge import SqlKnowledgeBaseRepository
from onboarding.infrastructure.database.repositories.requests import SqlRequestRepository
from onboarding.infrastructure.database.repositories.steps import SqlStepRepository
from onboarding.infrastructure.database.repositories.suppliers import SqlSupplierRepository
from onboarding.infrastructure.database.repositories.verification import (
    SqlVerificationRepository,
)

__all__ = [
    "SqlChatRepository",
    "SqlDecisionRepository",
    "SqlDocumentRepository",
    "SqlEmailRepository",
    "SqlKnowledgeBaseRepository",
    "SqlRequestRepository",
    "SqlStepRepository",
    "SqlSupplierRepository",
    "SqlVerificationRepository",
]
