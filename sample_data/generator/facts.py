"""Loads facts.yaml into typed objects and checks it against the document-type schemas (T57)."""

from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, model_validator

from onboarding.domain.rules.extraction.document_schema import DocumentSchema
from onboarding.domain.enums import DocType, EmailStatus, RequestStatus
from onboarding.infrastructure.document_types import load_document_schemas

ROOT = Path(__file__).resolve().parents[2]
FACTS_PATH = Path(__file__).with_name("facts.yaml")
SCHEMA_DIR = ROOT / "config" / "document_types"

DocFormat = Literal["text_pdf", "scanned_pdf", "xlsx", "csv", "photo_png", "photo_jpg"]
ExtraKind = Literal["corrupt_pdf", "docx"]


class FieldValue(BaseModel):
    model_config = ConfigDict(frozen=True)

    shown: str  # exactly as it appears in the document
    value: Any  # normalised answer

    @classmethod
    def parse(cls, raw: Any) -> "FieldValue":
        if isinstance(raw, dict):
            return cls(shown=str(raw["shown"]), value=raw["value"])
        return cls(shown=str(raw), value=str(raw))


class DocumentFacts(BaseModel):
    doc_type: DocType
    file: str
    format: DocFormat
    fields: dict[str, FieldValue]

    @model_validator(mode="before")
    @classmethod
    def _parse_fields(cls, data: dict) -> dict:
        data = dict(data)
        data["fields"] = {k: FieldValue.parse(v) for k, v in (data.get("fields") or {}).items()}
        return data


class ExtraFile(BaseModel):
    file: str
    kind: ExtraKind
    brief: str = ""


class EmailFacts(BaseModel):
    from_name: str
    from_address: str
    subject: str
    date: datetime
    message_id: str
    body_brief: str


class Expected(BaseModel):
    email_status: EmailStatus
    queue: RequestStatus | None
    reasons: list[str]


class CaseFacts(BaseModel):
    id: str
    summary: str
    expected: Expected
    email: EmailFacts
    documents: list[DocumentFacts]
    extra_files: list[ExtraFile] = []
    existing_supplier: dict[str, str] | None = None

    def files(self) -> list[str]:
        """Attachment file names in order, each once (documents sharing a file are merged)."""
        names: list[str] = []
        for name in [d.file for d in self.documents] + [e.file for e in self.extra_files]:
            if name not in names:
                names.append(name)
        return names


class Facts(BaseModel):
    buyer: dict[str, str]
    cases: list[CaseFacts]

    def case(self, case_id: str) -> CaseFacts:
        return next(c for c in self.cases if c.id == case_id)


def iban_is_valid(iban: str) -> bool:
    """ISO 13616 / ISO 7064 mod-97 check."""
    s = iban.replace(" ", "").upper()
    if len(s) < 15 or not s[:2].isalpha() or not s[2:4].isdigit():
        return False
    rearranged = s[4:] + s[:4]
    return int("".join(str(int(c, 36)) for c in rearranged)) % 97 == 1


def check_facts(facts: Facts, schemas: dict[DocType, DocumentSchema]) -> list[str]:
    """Every problem with the facts, as readable messages (empty = all good)."""
    problems: list[str] = []
    seen_ids: set[str] = set()
    for case in facts.cases:
        if case.id in seen_ids:
            problems.append(f"duplicate case id {case.id}")
        seen_ids.add(case.id)
        for doc in case.documents:
            where = f"{case.id}/{doc.file}/{doc.doc_type}"
            schema = schemas[doc.doc_type]
            unknown = set(doc.fields) - set(schema.field_names)
            if unknown:
                problems.append(f"{where}: fields not in the schema: {sorted(unknown)}")
            missing = {f.name for f in schema.required_fields} - set(doc.fields)
            if missing:
                problems.append(f"{where}: required fields missing: {sorted(missing)}")
            for name, fv in doc.fields.items():
                if name == "iban" and not iban_is_valid(fv.shown):
                    problems.append(f"{where}: invalid IBAN checksum {fv.shown}")
            # documents merged into one file must share its format
            same_file = [d for d in case.documents if d.file == doc.file]
            if len({d.format for d in same_file}) > 1:
                problems.append(f"{where}: documents in one file have different formats")
        if case.existing_supplier and not iban_is_valid(case.existing_supplier["iban"]):
            problems.append(f"{case.id}: existing supplier IBAN checksum invalid")
    return problems


def load_facts(path: Path = FACTS_PATH) -> Facts:
    facts = Facts.model_validate(yaml.safe_load(path.read_text()))
    problems = check_facts(facts, load_document_schemas(SCHEMA_DIR))
    if problems:
        raise ValueError("facts.yaml has problems:\n- " + "\n- ".join(problems))
    return facts
