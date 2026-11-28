"""The mailbox contract (Gmail intake, P1): a connected, selected folder."""

from typing import Protocol


class MailboxClient(Protocol):
    """Raises `MailboxError` from `domain.exceptions` when a command fails."""

    @property
    def uidvalidity(self) -> str: ...

    def unseen_uids(self) -> list[str]: ...

    def fetch_raw(self, uid: str) -> bytes:
        """The whole message as RFC 822 bytes, without marking it read (P2)."""
        ...

    def mark_seen(self, uid: str) -> None: ...

    def close(self) -> None: ...
