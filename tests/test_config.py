import os

import pytest

from onboarding.infrastructure.config import Settings

LANGSMITH_VARS = (
    "LANGSMITH_TRACING",
    "LANGSMITH_API_KEY",
    "LANGSMITH_PROJECT",
    "LANGSMITH_ENDPOINT",
)


@pytest.fixture
def clean_langsmith_env(monkeypatch):
    for var in LANGSMITH_VARS:
        monkeypatch.delenv(var, raising=False)
    # monkeypatch restores whatever export_tracing_env() writes once the test ends
    for var in LANGSMITH_VARS:
        monkeypatch.setenv(var, "placeholder")
        monkeypatch.delenv(var)


def test_tiered_model_defaults():
    s = Settings(_env_file=None)
    assert s.model_for("gate") == "claude-haiku-5-5"
    assert s.model_for("classify") == "claude-haiku-5-5"
    assert s.model_for("extract") == "claude-sonnet-5-5"
    assert s.model_for("agent") == "claude-opus-5-5"
    assert s.model_for("chat") == "claude-opus-5-5"


def test_model_overridden_by_environment(monkeypatch):
    monkeypatch.setenv("LLM_MODEL_EXTRACT", "claude-opus-5-5")
    assert Settings(_env_file=None).model_for("extract") == "claude-opus-5-5"


def test_embedding_defaults():
    s = Settings(_env_file=None)
    assert s.embedding_model == "text-embedding-3-small"
    assert s.embedding_dimensions == 1536


def test_tracing_settings_from_env_file_are_exported(tmp_path, clean_langsmith_env):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "LANGSMITH_TRACING=true\nLANGSMITH_API_KEY=test-key\nLANGSMITH_PROJECT=demo\n"
    )
    Settings(_env_file=env_file).export_tracing_env()
    assert os.environ["LANGSMITH_TRACING"] == "true"
    assert os.environ["LANGSMITH_API_KEY"] == "test-key"
    assert os.environ["LANGSMITH_PROJECT"] == "demo"
    assert "LANGSMITH_ENDPOINT" not in os.environ  # unset values are left alone


def test_real_environment_variable_wins_over_env_file(tmp_path, clean_langsmith_env, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("LANGSMITH_PROJECT=from-file\n")
    monkeypatch.setenv("LANGSMITH_PROJECT", "from-env")
    Settings(_env_file=env_file).export_tracing_env()
    assert os.environ["LANGSMITH_PROJECT"] == "from-env"


def test_tracing_off_is_exported_as_false(clean_langsmith_env):
    Settings(_env_file=None).export_tracing_env()
    assert os.environ["LANGSMITH_TRACING"] == "false"
    assert "LANGSMITH_API_KEY" not in os.environ
