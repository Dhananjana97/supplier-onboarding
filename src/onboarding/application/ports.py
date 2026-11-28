"""What the use cases need from the outside world, as small interfaces (T55).

The application layer may not import Celery; the worker and web layers pass in a Dispatcher
that sends the real queue messages.
"""

import uuid
from typing import Protocol


class Dispatcher(Protocol):
    def process_email(self, email_id: uuid.UUID) -> None: ...

    def process_request(self, request_id: uuid.UUID) -> None: ...


class MailboxClient(Protocol):
    """A connected, selected mailbox folder (Gmail intake, P1). Implemented over IMAP."""

    @property
    def uidvalidity(self) -> str: ...

    def unseen_uids(self) -> list[str]: ...

    def fetch_raw(self, uid: str) -> bytes:
        """The whole message as RFC 822 bytes, without marking it read (P2)."""
        ...

    def mark_seen(self, uid: str) -> None: ...

    def close(self) -> None: ...
