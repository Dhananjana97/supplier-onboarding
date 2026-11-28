"""File-reading contracts (T32, T33): attachment bytes → Markdown pages, raw `.eml` → email."""

from typing import Protocol

from onboarding.domain.rules.extraction.pages import PageContent
from onboarding.domain.rules.intake.email import ParsedEmail
from onboarding.domain.rules.intake.file_type import FileType


class DocumentReader(Protocol):
    """Raises `ReadError` from `domain.exceptions` when the file can't be read."""

    def __call__(self, file_type: FileType, data: bytes) -> list[PageContent]: ...


class EmlParser(Protocol):
    """Raises `EmlError` from `domain.exceptions` when the bytes are not a readable email."""

    def __call__(self, raw: bytes) -> ParsedEmail: ...
