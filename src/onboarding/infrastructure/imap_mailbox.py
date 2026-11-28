"""IMAP mailbox over TLS with the stdlib `imaplib` (Gmail intake, P1, P2).

UIDs are used throughout (stable within one UIDVALIDITY), messages are fetched with
`BODY.PEEK[]` so fetching never marks them read, and `\\Seen` is set only by `mark_seen()`.
The password is never put in an error message or a log line.
"""

import imaplib


class MailboxError(RuntimeError):
    """An IMAP command failed (the server's reply is in the message; no credentials)."""


class ImapMailbox:
    def __init__(self, conn: imaplib.IMAP4, uidvalidity: str) -> None:
        self._conn = conn
        self._uidvalidity = uidvalidity

    @classmethod
    def connect(
        cls, *, host: str, port: int, user: str, password: str, folder: str, timeout: float
    ) -> "ImapMailbox":
        conn = imaplib.IMAP4_SSL(host, port, timeout=timeout)
        try:
            conn.login(user, password)
            typ, data = conn.select(_quote(folder))
            _check(typ, data, f"select {folder}")
            _, values = conn.response("UIDVALIDITY")
            uidvalidity = values[0].decode() if values and values[0] else "0"
        except Exception:
            _safe_logout(conn)
            raise
        return cls(conn, uidvalidity)

    @property
    def uidvalidity(self) -> str:
        return self._uidvalidity

    def unseen_uids(self) -> list[str]:
        self._conn.noop()  # let the server report mail that arrived since the last poll
        typ, data = self._conn.uid("SEARCH", None, "UNSEEN")
        _check(typ, data, "search")
        return [u.decode() for u in (data[0] or b"").split()]

    def fetch_raw(self, uid: str) -> bytes:
        typ, data = self._conn.uid("FETCH", uid, "(BODY.PEEK[])")
        _check(typ, data, f"fetch {uid}")
        for item in data:
            if isinstance(item, tuple) and len(item) == 2 and isinstance(item[1], bytes):
                return item[1]
        raise MailboxError(f"fetch {uid}: no message body in the reply")

    def mark_seen(self, uid: str) -> None:
        typ, data = self._conn.uid("STORE", uid, "+FLAGS", "(\\Seen)")
        _check(typ, data, f"mark {uid} read")

    def close(self) -> None:
        _safe_logout(self._conn)


def _quote(folder: str) -> str:
    return folder if folder.isalnum() else '"' + folder.replace('"', '\\"') + '"'


def _check(typ: str, data: list, what: str) -> None:
    if typ != "OK":
        detail = data[0].decode(errors="replace") if data and isinstance(data[0], bytes) else ""
        raise MailboxError(f"IMAP {what} failed: {typ} {detail}".strip())


def _safe_logout(conn: imaplib.IMAP4) -> None:
    try:
        conn.logout()
    except (imaplib.IMAP4.error, OSError):  # already closed or dropped: nothing left to do
        return
