"""Local file storage: round trip and safe paths (T49)."""

import pytest

from onboarding.domain.rules.intake.storage_keys import attachment_key, email_key
from onboarding.infrastructure.storage import LocalStorage


def test_local_storage_round_trip_and_paths(tmp_path):
    storage = LocalStorage(tmp_path)
    key = storage.save(attachment_key("req", "att", "../../etc/passwd bad name.pdf"), b"data")
    assert key == "req/att-passwd_bad_name.pdf"
    assert storage.read(key) == b"data"
    assert email_key("e1") == "emails/e1.eml"
    with pytest.raises(ValueError):
        storage.save("../outside.txt", b"x")


def test_missing_key_raises_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        LocalStorage(tmp_path).read("req/nothing.pdf")
