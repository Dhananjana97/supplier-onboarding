"""Case objects (D-R1): plain dataclasses, one file per aggregate. Repositories return these and
map them to and from the database; nothing here knows about storage.

Every entity gets its id when it is created (not when it is saved), so a use case can link
objects before the first commit.
"""

from onboarding.domain.entities.chat import ChatMessage
from onboarding.domain.entities.decision import Decision
from onboarding.domain.entities.document import Document, ExtractedField, Page
from onboarding.domain.entities.email import Email
from onboarding.domain.entities.knowledge import KbChunk, KbSource
from onboarding.domain.entities.request import Attachment, OnboardingRequest
from onboarding.domain.entities.step import PipelineStep
from onboarding.domain.entities.supplier import Supplier
from onboarding.domain.entities.verification import CheckResult, Finding

__all__ = [
    "Attachment",
    "ChatMessage",
    "CheckResult",
    "Decision",
    "Document",
    "Email",
    "ExtractedField",
    "Finding",
    "KbChunk",
    "KbSource",
    "OnboardingRequest",
    "Page",
    "PipelineStep",
    "Supplier",
]
