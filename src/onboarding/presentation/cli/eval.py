"""python -m onboarding.presentation.cli.eval accuracy [--record DIR | --replay DIR] [--out PREFIX]

Runs every sample email through the real pipeline in-process into its own database
(`<db>_eval`, emptied first), compares the extracted fields with sample_data/answers.yaml and
writes a Markdown + JSON report (D-P9c). Live by default; --record also writes every LLM and
embedding response to DIR (T20); --replay answers from DIR without any API key.
"""

import argparse
import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import yaml
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import Session

from onboarding.application.evaluation.accuracy import summarise, to_markdown
from onboarding.application.evaluation.collect import collect_case
from onboarding.application.evaluation.runner import REFERENCE_DATE, run_email
from onboarding.application.kb import load_kb
from onboarding.infrastructure.config import get_settings
from onboarding.infrastructure.document_types import load_document_schemas
from onboarding.infrastructure.gate_config import load_keywords
from onboarding.infrastructure.kb_sources import get_confidence_rules, read_policy, read_suppliers
from onboarding.infrastructure.llm.client import AnthropicLLM
from onboarding.infrastructure.llm.embeddings import OpenAIEmbedder
from onboarding.infrastructure.llm.recording import (
    ROLES,
    RecordingEmbedder,
    RecordingLLM,
    pinned_models,
)
from onboarding.infrastructure.llm.redacting import RedactingLLM

ROOT = Path.cwd()
TABLES = ["chat_message", "decision", "pipeline_step", "finding", "check_result", "extracted_field", "document",
          "page", "attachment", "onboarding_request", "email", "kb_chunk", "kb_source", "supplier"]  # fmt: skip


def eval_database() -> str:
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
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", target)
    command.upgrade(cfg, "head")
    return target


def providers(mode: str, folder: Path | None, case: str, pins: dict | None):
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


class Counting:
    """Counts calls on the provider LLM (P4)."""

    def __init__(self, inner):
        self.inner, self.calls = inner, 0

    def __getattr__(self, name):
        attr = getattr(self.inner, name)
        if name in ("text", "structured", "tools", "stream"):

            def wrapped(*a, **k):
                self.calls += 1
                return attr(*a, **k)

            return wrapped
        return attr


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m onboarding.presentation.cli.eval", description=__doc__
    )
    parser.add_argument("command", choices=["accuracy"])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--record", type=Path, metavar="DIR")
    group.add_argument("--replay", type=Path, metavar="DIR")
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "accuracy-report")
    args = parser.parse_args()
    mode = "record" if args.record else "replay" if args.replay else "live"
    folder = args.record or args.replay

    settings = get_settings()
    pins = pinned_models(folder, settings, record=mode == "record") if folder else None
    schemas = load_document_schemas(settings.document_types_dir)
    keywords = load_keywords(settings.gate_config)
    answers = yaml.safe_load((ROOT / "sample_data" / "answers.yaml").read_text())["cases"]
    engine = create_engine(eval_database())
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {', '.join(TABLES)} CASCADE"))

    _, kb_embedder = providers(mode, folder, "_kb", pins)
    with Session(engine) as session:
        load_kb(
            session,
            kb_embedder,
            read_policy(settings.kb_policy_path),
            read_suppliers(settings.kb_suppliers_csv),
        )

    all_fields, cases = [], []
    with tempfile.TemporaryDirectory() as tmp:
        for case_id, answer in answers.items():
            raw_llm, embedder = providers(mode, folder, case_id, pins)
            counting = Counting(raw_llm)
            run = run_email(
                ROOT / "sample_data" / "emails" / f"{case_id}.eml", work_dir=Path(tmp) / case_id,
                session_factory=lambda: Session(engine), llm=RedactingLLM(counting), embedder=embedder,
                schemas=schemas, keywords=keywords, today=REFERENCE_DATE, max_workers=4 if mode == "live" else 1,
            )  # fmt: skip
            with Session(engine) as session:
                fields, case = collect_case(session, case_id, answer, run, schemas, counting.calls)
            all_fields += fields
            cases.append(case)
            print(f"{case_id}: {case.email_status} → {case.queue} (confidence {case.confidence}), "
                  f"{sum(f.outcome == 'correct' for f in fields)}/{len(fields)} fields correct")  # fmt: skip
    engine.dispose()

    summary = summarise(all_fields, cases, get_confidence_rules().high_threshold)
    models = pins["llm"] if pins else {r: settings.model_for(r) for r in ROLES}
    meta = {
        "date": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"), "mode": mode,
        "models": {r: models[r] for r in ("gate", "classify", "extract", "agent")},
        "embedding_model": pins["embedding_model"] if pins else settings.embedding_model,
        "reference_date": REFERENCE_DATE.isoformat(),
    }  # fmt: skip
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.with_suffix(".md").write_text(to_markdown(summary, meta))
    args.out.with_suffix(".json").write_text(
        json.dumps({"meta": meta, **summary}, indent=1, default=str) + "\n"
    )
    o = summary["overall"]
    print(f"accuracy {o['correct']}/{o['fields']} ({(o['accuracy'] or 0) * 100:.1f}%), invented {o['invented']}; "
          f"report → {args.out.with_suffix('.md')}")  # fmt: skip


if __name__ == "__main__":
    main()
