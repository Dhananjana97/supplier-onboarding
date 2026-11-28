"""Gmail intake settings: off by default, password never shown."""

from onboarding.infrastructure.config import Settings


def _settings(tmp_path, **kw) -> Settings:
    return Settings(
        _env_file=None,
        data_dir=str(tmp_path),
        imap_user="demo@gmail.example",
        imap_password="app-password-secret",
        **kw,
    )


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
