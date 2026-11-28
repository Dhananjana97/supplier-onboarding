"""Gmail intake over IMAP (gmail-imap-intake plan): poller, back-off, IMAP adapter, settings."""

import imaplib
import logging
from pathlib import Path

import pytest

from onboarding.domain.exceptions import MailboxError
from onboarding.infrastructure.config import Settings
from onboarding.infrastructure.mailbox.imap import ImapMailbox
from onboarding.presentation.intake.gmail_poller import (
    MAX_BACKOFF_SECONDS,
    Backoff,
    message_filename,
    poll_once,
    run,
    write_atomically,
)
from onboarding.presentation.intake.watcher import StableFiles
from tests.fake_mailbox import FakeMailbox

ROOT = Path(__file__).resolve().parents[1]
EML = (ROOT / "sample_data" / "emails" / "01-clean-it-services.eml").read_bytes()


# ── poll_once ───────────────────────────────────────────────────────────────────


def test_unread_messages_become_eml_files_then_marked_read(tmp_path):
    box = FakeMailbox({"11": EML, "12": b"From: a@b.example\r\n\r\nhi"}, inbox=tmp_path)
    result = poll_once(box, tmp_path)
    assert result.handed_off == ["11", "12"] and result.failed == []
    assert (tmp_path / "gmail-7-11.eml").read_bytes() == EML
    assert box.seen == {"11", "12"}
    # P2: each message was marked read only once its file was on disk
    assert "gmail-7-11.eml" in box.files_when_marked["11"]
    assert "gmail-7-12.eml" in box.files_when_marked["12"]


def test_nothing_unread_writes_nothing(tmp_path):
    box = FakeMailbox({"11": EML})
    box.seen.add("11")
    assert poll_once(box, tmp_path).handed_off == []
    assert list(tmp_path.iterdir()) == []


def test_file_name_shows_the_gmail_message():
    assert message_filename("123", "45") == "gmail-123-45.eml"


def test_failed_fetch_is_left_unread_and_the_rest_carry_on(tmp_path):
    box = FakeMailbox({"1": EML, "2": EML})
    box.fail_fetch.add("1")
    result = poll_once(box, tmp_path)
    assert result.failed == ["1"] and result.handed_off == ["2"]
    assert box.seen == {"2"}
    assert not (tmp_path / "gmail-7-1.eml").exists()


def test_failed_write_is_left_unread(tmp_path):
    not_a_folder = tmp_path / "inbox"
    not_a_folder.write_text("a file where the folder should be")
    box = FakeMailbox({"1": EML})
    result = poll_once(box, not_a_folder)
    assert result.failed == ["1"] and box.seen == set()


def test_mark_read_failure_still_hands_off(tmp_path):
    box = FakeMailbox({"1": EML})
    box.fail_mark.add("1")
    result = poll_once(box, tmp_path)
    assert result.handed_off == ["1"]
    assert (tmp_path / "gmail-7-1.eml").exists()
    assert box.seen == set()  # read again next poll; intake skips the repeat by Message-ID


def test_dropped_connection_is_raised_for_the_caller(tmp_path):
    class Dropping(FakeMailbox):
        def fetch_raw(self, uid):
            raise imaplib.IMAP4.abort("socket error: EOF")

    with pytest.raises(imaplib.IMAP4.abort):
        poll_once(Dropping({"1": EML}), tmp_path)


# ── atomic hand-off ─────────────────────────────────────────────────────────────


def test_write_leaves_no_part_file(tmp_path):
    write_atomically(tmp_path, "gmail-7-1.eml", EML)
    assert [p.name for p in tmp_path.iterdir()] == ["gmail-7-1.eml"]


def test_watcher_ignores_a_half_written_part_file(tmp_path):
    (tmp_path / ".gmail-7-1.eml.part").write_bytes(EML[:100])
    stable = StableFiles()
    assert stable.ready(tmp_path) == [] and stable.ready(tmp_path) == []


def test_watcher_picks_up_the_handed_off_file(tmp_path):
    poll_once(FakeMailbox({"1": EML}), tmp_path)
    stable = StableFiles()
    stable.ready(tmp_path)
    assert stable.ready(tmp_path) == [tmp_path / "gmail-7-1.eml"]


# ── run loop and back-off (P3) ──────────────────────────────────────────────────


def test_backoff_doubles_up_to_five_minutes_and_resets():
    b = Backoff(15)
    waits = [b.next() for _ in range(7)]
    assert waits == [15, 30, 60, 120, 240, MAX_BACKOFF_SECONDS, MAX_BACKOFF_SECONDS]
    b.reset()
    assert b.next() == 15


def _settings(tmp_path, **kw) -> Settings:
    return Settings(
        _env_file=None,
        data_dir=str(tmp_path),
        imap_user="demo@gmail.example",
        imap_password="app-password-secret",
        **kw,
    )


def _loop(n: int):
    sleeps: list[float] = []
    return sleeps, sleeps.append, (lambda: len(sleeps) >= n)


def test_login_failures_back_off_then_recover(tmp_path, caplog):
    attempts = []
    box = FakeMailbox({"1": EML})

    def connect():
        attempts.append(1)
        if len(attempts) <= 2:
            raise imaplib.IMAP4.error("b'[AUTHENTICATIONFAILED] Invalid credentials (Failure)'")
        return box

    settings = _settings(tmp_path)
    sleeps, sleep, stop = _loop(4)
    with caplog.at_level(logging.INFO, logger="onboarding.gmail"):
        run(settings, connect, sleep=sleep, should_stop=stop)
    assert sleeps == [15, 30, 15, 15]
    assert (tmp_path / "inbox" / "gmail-7-1.eml").exists()
    assert "AUTHENTICATIONFAILED" in caplog.text
    assert "app-password-secret" not in caplog.text
    assert box.closed  # closed when the loop stops


def test_dropped_connection_reconnects(tmp_path):
    boxes = []

    class DropsOnce(FakeMailbox):
        def unseen_uids(self):
            if len(boxes) == 1:
                raise imaplib.IMAP4.abort("socket error: EOF")
            return super().unseen_uids()

    def connect():
        boxes.append(DropsOnce({"1": EML}))
        return boxes[-1]

    sleeps, sleep, stop = _loop(2)
    run(_settings(tmp_path), connect, sleep=sleep, should_stop=stop)
    assert len(boxes) == 2 and boxes[0].closed
    assert sleeps == [15, 15]
    assert boxes[1].seen == {"1"}


def test_poll_interval_is_configurable(tmp_path):
    sleeps, sleep, stop = _loop(2)
    run(
        _settings(tmp_path, imap_poll_seconds=5),
        lambda: FakeMailbox({}),
        sleep=sleep,
        should_stop=stop,
    )
    assert sleeps == [5, 5]


# ── settings ────────────────────────────────────────────────────────────────────


def test_gmail_is_off_by_default():
    s = Settings(_env_file=None)
    assert not s.imap_enabled
    assert (s.imap_host, s.imap_port, s.imap_folder, s.imap_poll_seconds) == (
        "imap.gmail.com",
        993,
        "INBOX",
        15.0,
    )


def test_password_is_hidden_in_settings_output(tmp_path):
    s = _settings(tmp_path)
    assert s.imap_enabled
    assert "app-password-secret" not in repr(s) and "app-password-secret" not in str(s)


# ── IMAP adapter (P1, P2) ───────────────────────────────────────────────────────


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
