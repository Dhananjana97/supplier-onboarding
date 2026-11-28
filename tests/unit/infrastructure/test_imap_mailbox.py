"""The IMAP mailbox adapter over a fake connection (Gmail intake)."""

import pytest

from onboarding.domain.exceptions import MailboxError
from onboarding.infrastructure.mailbox.imap import ImapMailbox


class FakeConn:
    def __init__(self, replies):
        self.replies = replies
        self.calls = []
        self.logged_out = False

    def noop(self):
        self.calls.append(("NOOP",))
        return "OK", [b""]

    def uid(self, command, *args):
        self.calls.append((command, *args))
        return self.replies[command]

    def logout(self):
        self.logged_out = True


def test_adapter_searches_unseen():
    conn = FakeConn({"SEARCH": ("OK", [b"4 9 12"])})
    assert ImapMailbox(conn, "7").unseen_uids() == ["4", "9", "12"]
    assert ("SEARCH", None, "UNSEEN") in conn.calls


def test_adapter_search_with_no_mail():
    assert ImapMailbox(FakeConn({"SEARCH": ("OK", [b""])}), "7").unseen_uids() == []


def test_adapter_fetches_without_marking_read():
    conn = FakeConn({"FETCH": ("OK", [(b"1 (UID 9 BODY[] {5}", b"hello"), b")"])})
    assert ImapMailbox(conn, "7").fetch_raw("9") == b"hello"
    assert conn.calls == [("FETCH", "9", "(BODY.PEEK[])")]


def test_adapter_marks_read_with_seen_flag():
    conn = FakeConn({"STORE": ("OK", [b"9 (FLAGS (\\Seen))"])})
    ImapMailbox(conn, "7").mark_seen("9")
    assert conn.calls == [("STORE", "9", "+FLAGS", "(\\Seen)")]


def test_adapter_turns_a_refused_command_into_mailbox_error():
    conn = FakeConn({"FETCH": ("NO", [b"message gone"])})
    with pytest.raises(MailboxError, match="message gone"):
        ImapMailbox(conn, "7").fetch_raw("9")


def test_adapter_fetch_without_body_is_an_error():
    with pytest.raises(MailboxError, match="no message body"):
        ImapMailbox(FakeConn({"FETCH": ("OK", [None])}), "7").fetch_raw("9")


def test_adapter_close_logs_out_and_ignores_errors():
    conn = FakeConn({})
    ImapMailbox(conn, "7").close()
    assert conn.logged_out

    class Broken(FakeConn):
        def logout(self):
            raise OSError("already closed")

    ImapMailbox(Broken({}), "7").close()  # no error
