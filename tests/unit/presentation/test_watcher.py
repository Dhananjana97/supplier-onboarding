"""The drop-folder watcher: only complete .eml files are taken in (T28)."""

import os
from pathlib import Path

from onboarding.presentation.intake.gmail_poller import (
    poll_once,
)
from onboarding.presentation.intake.watcher import StableFiles
from tests.fakes.mailbox import FakeMailbox

ROOT = Path(__file__).resolve().parents[3]


EML = (ROOT / "sample_data" / "emails" / "01-clean-it-services.eml").read_bytes()


def test_watcher_takes_only_eml_files_whose_size_is_stable(tmp_path):
    stable = StableFiles()
    a = tmp_path / "a.eml"
    a.write_bytes(b"one")
    (tmp_path / "notes.txt").write_bytes(b"ignored")
    assert stable.ready(tmp_path) == []  # first sight (also files present at start)
    a.write_bytes(b"one two")  # still being written
    assert stable.ready(tmp_path) == []
    assert stable.ready(tmp_path) == [a]  # unchanged across two polls
    os.remove(a)
    assert stable.ready(tmp_path) == []


def test_watcher_ignores_a_half_written_part_file(tmp_path):
    (tmp_path / ".gmail-7-1.eml.part").write_bytes(EML[:100])
    stable = StableFiles()
    assert stable.ready(tmp_path) == [] and stable.ready(tmp_path) == []


def test_watcher_picks_up_the_handed_off_file(tmp_path):
    poll_once(FakeMailbox({"1": EML}), tmp_path)
    stable = StableFiles()
    stable.ready(tmp_path)
    assert stable.ready(tmp_path) == [tmp_path / "gmail-7-1.eml"]
