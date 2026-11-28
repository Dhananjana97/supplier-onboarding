"""Application settings, read from environment variables (and `.env` when present)."""

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# Where each LLM call is used. Each role has its own model setting (T53).
LLMRole = Literal["gate", "classify", "extract", "agent", "chat"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Infrastructure
    database_url: str = "postgresql+psycopg://onboarding:onboarding@localhost:5433/onboarding"
    broker_url: str = "amqp://guest:guest@localhost:5672//"
    rabbitmq_api_url: str = "http://localhost:15672"  # management API, system page (D-P8j)
    data_dir: str = "data"
    document_types_dir: str = "config/document_types"  # T57
    gate_config: str = "config/gate.yaml"  # P5
    officer_name: str = "Demo Officer"  # D-P3i: fixed demo user, no login
    policy_rules: str = "config/policy_rules.yaml"  # P3 (Phase 5)
    confidence_rules: str = "config/confidence.yaml"  # P3 (Phase 6)
    kb_policy_path: str = "sample_data/policy/supplier-onboarding-policy.md"  # D-P5e
    kb_suppliers_csv: str = "sample_data/suppliers.csv"  # D-P5e: first-load seed only
    watch_interval_seconds: float = 1.0  # D-P3b

    # Gmail intake over IMAP (gmail-imap-intake plan, D-G1–D-G8). Off until user + password are set.
    imap_host: str = "imap.gmail.com"
    imap_port: int = 993
    imap_user: str | None = None
    imap_password: SecretStr | None = None  # Gmail App Password; never logged
    imap_folder: str = "INBOX"  # D-G3
    imap_poll_seconds: float = 15.0  # D-G4
    imap_timeout_seconds: float = 30.0  # one slow network call can't hang the poller

    @property
    def imap_enabled(self) -> bool:
        return bool(self.imap_user and self.imap_password and self.imap_password.get_secret_value())

    @property
    def inbox_dir(self) -> Path:
        return Path(self.data_dir) / "inbox"

    @property
    def processed_dir(self) -> Path:
        return Path(self.data_dir) / "processed"

    @property
    def failed_dir(self) -> Path:
        return Path(self.data_dir) / "failed"

    @property
    def storage_dir(self) -> Path:
        return Path(self.data_dir) / "storage"

    # LLM provider and models (T3, T53) — change provider or model here, never in code
    llm_provider: Literal["anthropic"] = "anthropic"
    anthropic_api_key: str | None = None
    llm_model_gate: str = "claude-haiku-5-5"
    llm_model_classify: str = "claude-haiku-5-5"
    llm_model_extract: str = "claude-sonnet-5-5"
    llm_model_agent: str = "claude-opus-5-5"
    llm_model_chat: str = "claude-opus-5-5"

    # Embeddings (T7, T91: OpenAI text-embedding-3-small at its native 1536 dimensions)
    openai_api_key: str | None = None
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536

    # Tracing (T5). The LangSmith library reads only real environment variables, so these are
    # copied there by export_tracing_env() (T59) — that makes values from `.env` work outside
    # Docker too.
    langsmith_tracing: bool = False
    langsmith_api_key: str | None = None
    langsmith_project: str | None = None
    langsmith_endpoint: str | None = None

    def model_for(self, role: LLMRole) -> str:
        return getattr(self, f"llm_model_{role}")

    def export_tracing_env(self) -> None:
        """Copy the LangSmith settings into os.environ (T59).

        Settings already apply the precedence (environment variable over `.env`), so writing the
        resolved values back is safe. Unset values are left alone.
        """
        os.environ["LANGSMITH_TRACING"] = "true" if self.langsmith_tracing else "false"
        for name in ("langsmith_api_key", "langsmith_project", "langsmith_endpoint"):
            value = getattr(self, name)
            if value:
                os.environ[name.upper()] = value


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.export_tracing_env()
    return settings
