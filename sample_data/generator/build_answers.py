"""answers.yaml: the expected result of every case — email status, queue, and the correct value of
every field in every document (R47; used by the Phase 8 accuracy script)."""

from pathlib import Path
from typing import Any

import yaml

from onboarding.domain.enums import DocType
from onboarding.domain.rules.extraction.document_schema import DocumentSchema, FieldType
from sample_data.generator.facts import CaseFacts, Facts

FILE_STATUS = {"corrupt_pdf": "failed", "docx": "unsupported"}
COMPACT = {FieldType.IBAN, FieldType.BIC}  # normalised without spaces, upper case (D-P4i)


def _value(field_type: FieldType, shown: str, value: Any) -> Any:
    if field_type in COMPACT and isinstance(value, str):
        return "".join(value.split()).upper()
    return value


def case_answers(
    case: CaseFacts,
    schemas: dict[DocType, DocumentSchema],
    page_ranges: dict[tuple[str, int], tuple[int, int]],
) -> dict[str, Any]:
    files: list[dict[str, Any]] = []
    for name in case.files():
        docs = [(i, d) for i, d in enumerate(case.documents) if d.file == name]
        extra = next((e for e in case.extra_files if e.file == name), None)
        entry: dict[str, Any] = {
            "file": name,
            "status": FILE_STATUS[extra.kind] if extra else "ok",
            "documents": [],
        }
        for i, doc in docs:
            first, last = page_ranges.get((name, i), (1, 1))
            entry["documents"].append({
                "doc_type": doc.doc_type.value,
                "first_page": first,
                "last_page": last,
                "fields": {
                    f.name: (
                        {
                            "shown": doc.fields[f.name].shown,
                            "value": _value(f.type, doc.fields[f.name].shown, doc.fields[f.name].value),
                        }
                        if f.name in doc.fields else None
                    )
                    for f in schemas[doc.doc_type].fields
                },
            })  # fmt: skip
        files.append(entry)
    return {
        "summary": case.summary,
        "message_id": case.email.message_id,
        "email_status": case.expected.email_status.value,
        "queue": case.expected.queue.value if case.expected.queue else None,
        "reasons": case.expected.reasons,
        "files": files,
    }


def build_answers(
    facts: Facts,
    schemas: dict[DocType, DocumentSchema],
    page_ranges: dict[str, dict[tuple[str, int], tuple[int, int]]],
) -> dict[str, Any]:
    return {
        "note": "Generated from sample_data/generator/facts.yaml — do not edit by hand.",
        "cases": {c.id: case_answers(c, schemas, page_ranges.get(c.id, {})) for c in facts.cases},
    }


def write_answers(answers: dict[str, Any], path: Path) -> None:
    path.write_text(yaml.safe_dump(answers, sort_keys=False, allow_unicode=True, width=100))
