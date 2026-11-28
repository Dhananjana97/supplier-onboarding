"""The file-storage contract (T49): raw emails, attachments, page images by key."""

from typing import Protocol


class FileStorage(Protocol):
    def save(self, key: str, data: bytes) -> str: ...

    def read(self, key: str) -> bytes:
        """Raises FileNotFoundError when nothing is stored under the key."""
        ...
