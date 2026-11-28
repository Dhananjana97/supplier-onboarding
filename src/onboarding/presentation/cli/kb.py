"""python -m onboarding.presentation.cli.kb load — loads the policy and supplier list into the knowledge base.

Idempotent: a kind of chunk is re-embedded only when its content changed (D-P5d). Run by hand or
by the one-shot `kb-load` Compose service after migrations.
"""

import argparse
import json

from onboarding.application.kb import load_kb
from onboarding.infrastructure.config import get_settings
from onboarding.infrastructure.database.connection import sync_sessionmaker
from onboarding.infrastructure.kb_sources import read_policy, read_suppliers
from onboarding.infrastructure.llm.embeddings import get_embedder


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m onboarding.presentation.cli.kb", description=__doc__
    )
    parser.add_argument("command", choices=["load"])
    parser.parse_args()
    settings = get_settings()
    with sync_sessionmaker()() as session:
        summary = load_kb(
            session,
            get_embedder(),
            read_policy(settings.kb_policy_path),
            read_suppliers(settings.kb_suppliers_csv),
        )
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
