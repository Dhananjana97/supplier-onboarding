from onboarding.infrastructure.config import Settings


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
    assert s.embedding_model == "voyage-3.5"
    assert s.embedding_dimensions == 1024
