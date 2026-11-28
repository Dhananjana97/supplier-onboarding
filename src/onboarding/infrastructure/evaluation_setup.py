"""What the accuracy run needs besides the pipeline (Phase 9): its own emptied database
(`<db>_eval`, migrated to head) and the providers for live, record or replay mode (T20)."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import Session

from onboarding.infrastructure.config import get_settings
from onboarding.infrastructure.llm.client import AnthropicLLM
from onboarding.infrastructure.llm.embeddings import OpenAIEmbedder
from onboarding.infrastructure.llm.recording import (
    ROLES,
    RecordingEmbedder,
    RecordingLLM,
    pinned_models,
)

TABLES = ["chat_message", "decision", "pipeline_step", "finding", "check_result", "extracted_field", "document",
          "page", "attachment", "onboarding_request", "email", "kb_chunk", "kb_source", "supplier"]  # fmt: skip


def _eval_database(alembic_ini: Path) -> str:
    url = make_url(get_settings().database_url)
    name = f"{url.database}_eval"
    admin = create_engine(get_settings().database_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        if not conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": name}
        ).scalar():
            conn.execute(text(f'CREATE DATABASE "{name}"'))
    admin.dispose()
    target = url.set(database=name).render_as_string(hide_password=False)
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", target)
    command.upgrade(cfg, "head")
    return target


@contextmanager
def fresh_eval_database(alembic_ini: Path) -> Iterator[Callable[[], Session]]:
    """Creates and migrates `<db>_eval` if needed, empties it, yields a session factory."""
    engine = create_engine(_eval_database(alembic_ini))
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {', '.join(TABLES)} CASCADE"))
    try:
        yield lambda: Session(engine)
    finally:
        engine.dispose()


def pins(folder: Path | None, record: bool) -> dict | None:
    """The models recorded with the responses (replay ignores the .env models)."""
    return pinned_models(folder, get_settings(), record=record) if folder else None


def providers(mode: str, folder: Path | None, case: str, pins: dict | None):
    """(LLM, embedder) for a case: live providers, or recording / replaying ones in `folder`."""
    settings = get_settings()
    live_llm = AnthropicLLM(settings) if mode != "replay" else None
    live_emb = OpenAIEmbedder(settings) if mode != "replay" else None
    if mode == "live":
        return live_llm, live_emb
    rec = RecordingLLM(folder / case, live_llm, model_of=lambda role: pins["llm"][role])
    emb = RecordingEmbedder(
        folder / case, live_emb, pins["embedding_model"], pins["embedding_dimensions"]
    )
    return rec, emb


def models_used(pins: dict | None) -> tuple[dict[str, str], str]:
    """(model per LLM role, embedding model) for the report."""
    settings = get_settings()
    if pins:
        return pins["llm"], pins["embedding_model"]
    return {r: settings.model_for(r) for r in ROLES}, settings.embedding_model
