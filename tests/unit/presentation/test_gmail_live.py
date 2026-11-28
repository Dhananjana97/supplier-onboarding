"""Live check against the real Gmail account (P5). Read only: logs in, selects the folder and
lists unread messages; never fetches or marks anything. Skipped without IMAP settings; not in CI.

Run: uv run pytest -m gmail
"""

import pytest

from onboarding.infrastructure.config import Settings
from onboarding.presentation.bootstrap import mailbox_connector

pytestmark = pytest.mark.gmail


def test_can_log_in_and_list_unread():
    settings = Settings()
    if not settings.imap_enabled:
        pytest.skip("IMAP_USER / IMAP_PASSWORD not set")
    mailbox = mailbox_connector(settings)()
    try:
        assert mailbox.uidvalidity.isdigit()
        assert all(uid.isdigit() for uid in mailbox.unseen_uids())
    finally:
        mailbox.close()
