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

from onboarding.application.evaluation.accuracy import summarise, to_markdown
from onboarding.application.evaluation.collect import collect_case
from onboarding.application.evaluation.runner import REFERENCE_DATE, run_email
from onboarding.application.use_cases.load_knowledge_base import load_kb
from onboarding.presentation import bootstrap

ROOT = Path.cwd()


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

    ev = bootstrap.evaluation()
    pins = ev.pins(folder, record=mode == "record")
    answers = yaml.safe_load((ROOT / "sample_data" / "answers.yaml").read_text())["cases"]
    all_fields, cases = [], []
    with (
        ev.fresh_eval_database(ROOT / "alembic.ini") as sessions,
        tempfile.TemporaryDirectory() as tmp,
    ):
        _, kb_embedder = ev.providers(mode, folder, "_kb", pins)
        load_kb(bootstrap.unit_of_work(sessions), kb_embedder, *bootstrap.kb_sources())
        for case_id, answer in answers.items():
            raw_llm, embedder = ev.providers(mode, folder, case_id, pins)
            counting = Counting(raw_llm)
            deps = bootstrap.pipeline(
                sessions, llm_=bootstrap.redacting(counting), embedder_=embedder
            )
            run = run_email(
                ROOT / "sample_data" / "emails" / f"{case_id}.eml", work_dir=Path(tmp) / case_id,
                deps=deps, storage_for=bootstrap.storage, today=REFERENCE_DATE,
                max_workers=4 if mode == "live" else 1,
            )  # fmt: skip
            fields, case = collect_case(
                bootstrap.unit_of_work(sessions), case_id, answer, run, deps.schemas, counting.calls
            )
            all_fields += fields
            cases.append(case)
            print(f"{case_id}: {case.email_status} → {case.queue} (confidence {case.confidence}), "
                  f"{sum(f.outcome == 'correct' for f in fields)}/{len(fields)} fields correct")  # fmt: skip

    summary = summarise(all_fields, cases, bootstrap.confidence_rules().high_threshold)
    models, embedding_model = ev.models_used(pins)
    meta = {
        "date": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"), "mode": mode,
        "models": {r: models[r] for r in ("gate", "classify", "extract", "agent")},
        "embedding_model": embedding_model,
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
