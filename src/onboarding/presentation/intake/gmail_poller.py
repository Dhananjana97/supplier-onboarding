"""Gmail poller (gmail-imap-intake plan, D-G1–D-G8): every `IMAP_POLL_SECONDS` it takes each
unread message in the Gmail folder, writes it to data/inbox/ as an `.eml` file and only then
marks it read. The drop-folder watcher takes it from there, so intake is the same for both.

- Hand-off (D-G5): written under a hidden `.part` name, then renamed, so the watcher (which
  looks for `*.eml`) never sees half a file. Name `gmail-<uidvalidity>-<uid>.eml` (P4).
- Mark read after hand-off (P2): a crash in between only causes a repeat, which intake skips by
  Message-ID (R5).
- Failures (P3): a connection or login error is logged in one line (never the password) and the
  poller reconnects with back-off up to 5 minutes; one bad message is logged and left unread.

Run: python -m onboarding.presentation.intake.gmail_poller  (the `gmail` Compose service, profile "gmail")
"""

import logging
import os
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from onboarding.domain.exceptions import MailboxError
from onboarding.domain.interfaces.mailbox import MailboxClient
from onboarding.infrastructure.config import Settings, get_settings
from onboarding.infrastructure.mailbox.imap import ImapMailbox

log = logging.getLogger("onboarding.gmail")

MAX_BACKOFF_SECONDS = 300.0  # P3


def message_filename(uidvalidity: str, uid: str) -> str:
    return f"gmail-{uidvalidity}-{uid}.eml"


def write_atomically(folder: Path, name: str, raw: bytes) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    part = folder / f".{name}.part"
    part.write_bytes(raw)
    target = folder / name
    os.replace(part, target)
    return target


@dataclass
class PollResult:
    handed_off: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)


def poll_once(mailbox: MailboxClient, inbox_dir: Path) -> PollResult:
    """One pass over the unread messages.

    A failed fetch or file write leaves that message unread for the next poll. A dropped
    connection (socket error, `imaplib.IMAP4.abort`) is not caught here: the caller reconnects.
    """
    result = PollResult()
    for uid in mailbox.unseen_uids():
        name = message_filename(mailbox.uidvalidity, uid)
        try:
            raw = mailbox.fetch_raw(uid)
        except MailboxError as e:
            log.warning("message %s left unread: %s", uid, e)
            result.failed.append(uid)
            continue
        try:
            write_atomically(inbox_dir, name, raw)
        except OSError as e:
            log.warning("message %s left unread: cannot write %s: %s", uid, name, e)
            result.failed.append(uid)
            continue
        try:
            mailbox.mark_seen(uid)
        except MailboxError as e:  # saved; a repeat next poll is skipped by Message-ID (R5)
            log.warning("message %s saved as %s but not marked read: %s", uid, name, e)
        log.info("message %s → %s", uid, name)
        result.handed_off.append(uid)
    return result


class Backoff:
    """Waits the poll interval after the first failure, then doubles, up to the maximum."""

    def __init__(self, start: float, maximum: float = MAX_BACKOFF_SECONDS) -> None:
        self.start, self.maximum = start, maximum
        self._next = start

    def next(self) -> float:
        wait = self._next
        self._next = min(self._next * 2, self.maximum)
        return wait

    def reset(self) -> None:
        self._next = self.start


def run(
    settings: Settings,
    connect: Callable[[], MailboxClient],
    *,
    sleep: Callable[[float], None] = time.sleep,
    should_stop: Callable[[], bool] = lambda: False,
) -> None:
    mailbox: MailboxClient | None = None
    backoff = Backoff(settings.imap_poll_seconds)
    while not should_stop():
        try:
            if mailbox is None:
                mailbox = connect()
                log.info("connected to %s, folder %s", settings.imap_host, settings.imap_folder)
            poll_once(mailbox, settings.inbox_dir)
            backoff.reset()
            wait = settings.imap_poll_seconds
        except Exception as e:  # noqa: BLE001 - keep polling whatever goes wrong (P3)
            wait = backoff.next()
            log.warning(
                "Gmail not reachable (%s: %s); retrying in %.0f s", type(e).__name__, e, wait
            )
            if mailbox is not None:
                mailbox.close()
                mailbox = None
        sleep(wait)
    if mailbox is not None:
        mailbox.close()


def connect_from(settings: Settings) -> Callable[[], MailboxClient]:
    def connect() -> MailboxClient:
        return ImapMailbox.connect(
            host=settings.imap_host,
            port=settings.imap_port,
            user=settings.imap_user or "",
            password=settings.imap_password.get_secret_value() if settings.imap_password else "",
            folder=settings.imap_folder,
            timeout=settings.imap_timeout_seconds,
        )

    return connect


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    settings = get_settings()
    if not settings.imap_enabled:
        log.error("IMAP_USER and IMAP_PASSWORD must be set in .env to poll Gmail (see README)")
        sys.exit(1)
    log.info(
        "polling %s every %.0f s → %s",
        settings.imap_folder,
        settings.imap_poll_seconds,
        settings.inbox_dir,
    )
    run(settings, connect_from(settings))


if __name__ == "__main__":
    main()
