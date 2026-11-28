"""The Gmail poller: hand-off, mark read, failures and back-off (Gmail intake plan)."""

import imaplib
import logging
from pathlib import Path

import pytest

from onboarding.infrastructure.config import Settings
from onboarding.presentation.intake.gmail_poller import (
    MAX_BACKOFF_SECONDS,
    Backoff,
    message_filename,
    poll_once,
    run,
    write_atomically,
)
from tests.fakes.mailbox import FakeMailbox

ROOT = Path(__file__).resolve().parents[3]


EML = (ROOT / "sample_data" / "emails" / "01-clean-it-services.eml").read_bytes()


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


def test_write_leaves_no_part_file(tmp_path):
    write_atomically(tmp_path, "gmail-7-1.eml", EML)
    assert [p.name for p in tmp_path.iterdir()] == ["gmail-7-1.eml"]


def test_backoff_doubles_up_to_five_minutes_and_resets():
    b = Backoff(15)
    waits = [b.next() for _ in range(7)]
    assert waits == [15, 30, 60, 120, 240, MAX_BACKOFF_SECONDS, MAX_BACKOFF_SECONDS]
    b.reset()
    assert b.next() == 15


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
