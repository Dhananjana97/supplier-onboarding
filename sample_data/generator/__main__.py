"""Generates all sample data: `uv run python -m sample_data.generator`.

Run once; the output is committed (generate once, commit everything). Claude-written text is
cached in text/, so a re-run only calls the API for documents whose facts changed.
"""

import argparse
import shutil
from pathlib import Path

from onboarding.infrastructure.config import get_settings
from onboarding.infrastructure.document_types import load_document_schemas
from sample_data.generator import render_image, render_office, render_pdf
from sample_data.generator.build_answers import build_answers, write_answers
from sample_data.generator.build_eml import build_eml
from sample_data.generator.build_kb import build_suppliers, write_suppliers
from sample_data.generator.facts import SCHEMA_DIR, CaseFacts, load_facts
from sample_data.generator.write_text import (
    AnthropicTextClient,
    TextClient,
    write_document,
    write_docx_text,
    write_email,
)

OUT = Path(__file__).resolve().parents[1]  # sample_data/


def render_case(case: CaseFacts, client: TextClient | None, schemas, out: Path) -> dict:
    case_dir = out / "cases" / case.id
    if case_dir.exists():
        shutil.rmtree(case_dir)
    case_dir.mkdir(parents=True)
    page_ranges: dict[tuple[str, int], tuple[int, int]] = {}

    for name in dict.fromkeys(d.file for d in case.documents):
        indexed = [(i, d) for i, d in enumerate(case.documents) if d.file == name]
        written = [write_document(client, case, d, schemas[d.doc_type]) for _, d in indexed]
        fmt, path, seed = indexed[0][1].format, case_dir / name, f"{case.id}/{name}"
        if fmt == "text_pdf":
            ranges = render_pdf.render_text_pdf(written, path)
            page_ranges.update({(name, i): r for (i, _), r in zip(indexed, ranges, strict=True)})
        elif fmt == "scanned_pdf":
            render_image.render_scanned_pdf(written[0], path, seed)
        elif fmt in ("photo_png", "photo_jpg"):
            render_image.render_photo(written[0], path, seed)
        elif fmt == "xlsx":
            render_office.render_xlsx(written[0], path)
        elif fmt == "csv":
            render_office.render_csv(written[0], path)

    for extra in case.extra_files:
        if extra.kind == "corrupt_pdf":
            render_pdf.render_corrupt_pdf(case_dir / extra.file, seed=f"{case.id}/{extra.file}")
        elif extra.kind == "docx":
            render_office.render_docx(write_docx_text(client, case, extra), case_dir / extra.file)
    return page_ranges


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="never call the API (cache only)")
    args = parser.parse_args()

    facts = load_facts()
    schemas = load_document_schemas(SCHEMA_DIR)
    key = get_settings().anthropic_api_key
    client = None if args.offline or not key else AnthropicTextClient(key)

    (OUT / "emails").mkdir(exist_ok=True)
    all_ranges = {}
    for case in facts.cases:
        print(f"· {case.id}")
        all_ranges[case.id] = render_case(case, client, schemas, OUT)
        body = write_email(client, case, facts.buyer).body
        eml = build_eml(case, facts.buyer, body, OUT / "cases" / case.id)
        (OUT / "emails" / f"{case.id}.eml").write_bytes(eml)

    write_answers(build_answers(facts, schemas, all_ranges), OUT / "answers.yaml")
    write_suppliers(build_suppliers(facts), OUT / "suppliers.csv")
    print(f"done → {OUT}")


if __name__ == "__main__":
    main()
