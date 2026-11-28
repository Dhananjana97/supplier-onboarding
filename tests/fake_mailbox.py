"""In-memory MailboxClient for the Gmail poller tests (P1)."""

from pathlib import Path

from onboarding.infrastructure.imap_mailbox import MailboxError


class FakeMailbox:
    def __init__(
        self, messages: dict[str, bytes], *, uidvalidity: str = "7", inbox: Path | None = None
    ):
        self.messages = dict(messages)
        self.seen: set[str] = set()
        self.fail_fetch: set[str] = set()
        self.fail_mark: set[str] = set()
        self.closed = False
        self.inbox = inbox
        self.files_when_marked: dict[str, list[str]] = {}
        self._uidvalidity = uidvalidity

    @property
    def uidvalidity(self) -> str:
        return self._uidvalidity

    def unseen_uids(self) -> list[str]:
        return [u for u in self.messages if u not in self.seen]

    def fetch_raw(self, uid: str) -> bytes:
        if uid in self.fail_fetch:
            raise MailboxError(f"IMAP fetch {uid} failed: NO")
        return self.messages[uid]

    def mark_seen(self, uid: str) -> None:
        if uid in self.fail_mark:
            raise MailboxError(f"IMAP mark {uid} read failed: NO")
        if self.inbox is not None:
            self.files_when_marked[uid] = sorted(p.name for p in self.inbox.iterdir())
        self.seen.add(uid)

    def close(self) -> None:
        self.closed = True
