"""Claude writes the wording of each document and email from the facts (D-P2a, P4).

Every fact value must appear verbatim in the written text; if one is missing, Claude is asked
again with the list of missing values (up to MAX_ATTEMPTS). Verified text is saved under text/
with a hash of its inputs, so re-running the generator reuses it without calling the API.
"""

import hashlib
import json
from pathlib import Path
from typing import Any, Literal, Protocol

from pydantic import BaseModel

from onboarding.domain.rules.extraction.document_schema import DocumentSchema
from sample_data.generator.facts import CaseFacts, DocumentFacts, ExtraFile

MODEL = "claude-sonnet-5-5"  # P4
MAX_ATTEMPTS = 3
PROMPT_VERSION = "2"
TEXT_DIR = Path(__file__).with_name("text")


class Block(BaseModel):
    kind: Literal["heading", "paragraph", "field"]
    text: str = ""  # heading / paragraph
    label: str = ""  # field label
    value: str = ""  # field value, exactly as given in the facts


class WrittenDocument(BaseModel):
    title: str
    blocks: list[Block]

    def plain_text(self) -> str:
        lines = [self.title]
        for b in self.blocks:
            lines.append(f"{b.label}: {b.value}" if b.kind == "field" else b.text)
        return "\n".join(lines)


class WrittenEmail(BaseModel):
    body: str


class TextClient(Protocol):
    def write(self, prompt: str, schema: type[BaseModel]) -> Any: ...


class AnthropicTextClient:
    """Calls the Anthropic SDK directly (P4: the generator does not use the system's wrapper)."""

    def __init__(self, api_key: str | None):
        import anthropic

        self._client = anthropic.Anthropic(api_key=api_key)

    def write(self, prompt: str, schema: type[BaseModel]) -> Any:
        response = self._client.messages.parse(
            model=MODEL,
            max_tokens=8000,
            messages=[{"role": "user", "content": prompt}],
            output_format=schema,
        )
        if response.parsed_output is None:
            raise RuntimeError(f"no structured output (stop reason {response.stop_reason})")
        return response.parsed_output


STYLE = {
    "registration_form": (
        "a supplier registration form: a short heading, one introductory sentence, then the "
        "values as labelled form fields (kind=field), and a short declaration sentence at the end"
    ),
    "insurance_certificate": (
        "an insurance certificate issued by the insurer: a heading, a sentence certifying the "
        "cover, the key details as labelled fields, and a short closing paragraph"
    ),
    "bank_letter": (
        "a short formal confirmation letter from the bank to whom it may concern, confirming "
        "the account; key details as labelled fields, then a closing line from the bank"
    ),
}

RULES = """Rules:
- Use every value below exactly as written, character for character (same spacing, punctuation
  and capitals). Put each value in a field block whose `value` is that exact string.
- Field labels may be worded naturally and differently from the field names.
- Do not invent any other numbers, dates, amounts, IBANs, account numbers, addresses, phone
  numbers, email addresses, or names of people or companies. Generic wording is fine.
- Write only what this document itself would say. It is issued by the supplier, its insurer or
  its bank, knows nothing about the buyer's review, and must not hint at changes, problems,
  other documents or how it will be checked.
- Do not repeat the title as a heading.
- Keep it realistic and concise; English."""


def document_prompt(case: CaseFacts, doc: DocumentFacts, schema: DocumentSchema) -> str:
    values = "\n".join(
        f"- {name} ({schema.field(name).description}): {fv.shown}"
        for name, fv in doc.fields.items()
    )
    return (
        f"Write the text of {STYLE[doc.doc_type.value]}.\n"
        f"Document type: {schema.title}.\n\n"
        f"{RULES}\n\nValues:\n{values}"
    )


def email_prompt(case: CaseFacts, buyer: dict[str, str]) -> str:
    return (
        f"Write the body of an email from {case.email.from_name} <{case.email.from_address}> to "
        f'{buyer["name"]} ({buyer["inbox"]}), subject "{case.email.subject}".\n'
        f"What it says: {case.email.body_brief}\n"
        "Plain text, natural tone, signed with the sender's first name. Do not include any "
        "numbers, IBANs, amounts or dates. Return only the body."
    )


def docx_prompt(case: CaseFacts, extra: ExtraFile) -> str:
    return (
        f"Write a short document: {extra.brief}\n"
        "A title, two or three headings with a short paragraph each. Do not include any "
        "registration numbers, VAT numbers, IBANs, amounts or dates."
    )


def missing_values(text: str, doc: DocumentFacts) -> list[str]:
    return [fv.shown for fv in doc.fields.values() if fv.shown not in text]


def _hash(*parts: Any) -> str:
    raw = json.dumps([PROMPT_VERSION, *parts], sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _cached(path: Path, key: str) -> dict | None:
    if path.exists():
        data = json.loads(path.read_text())
        if data.get("key") == key:
            return data["content"]
    return None


def _save(path: Path, key: str, content: BaseModel) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"key": key, "content": content.model_dump()}, indent=2) + "\n")


def write_document(
    client: TextClient | None,
    case: CaseFacts,
    doc: DocumentFacts,
    schema: DocumentSchema,
    text_dir: Path = TEXT_DIR,
) -> WrittenDocument:
    path = text_dir / f"{case.id}__{Path(doc.file).stem}__{doc.doc_type.value}.json"
    prompt = document_prompt(case, doc, schema)
    key = _hash(prompt)
    if (cached := _cached(path, key)) is not None:
        return WrittenDocument.model_validate(cached)
    if client is None:
        raise RuntimeError(f"{path.name} needs writing but no API client is configured")
    feedback = ""
    for _ in range(MAX_ATTEMPTS):
        written: WrittenDocument = client.write(prompt + feedback, WrittenDocument)
        missing = missing_values(written.plain_text(), doc)
        if not missing:
            _save(path, key, written)
            return written
        feedback = (
            "\n\nYour previous answer left out these values or changed them; include each "
            "exactly as written: " + "; ".join(missing)
        )
    raise RuntimeError(f"{case.id}/{doc.file}: values still missing after retries: {missing}")


def write_email(
    client: TextClient | None, case: CaseFacts, buyer: dict[str, str], text_dir: Path = TEXT_DIR
) -> WrittenEmail:
    path = text_dir / f"{case.id}__email.json"
    prompt = email_prompt(case, buyer)
    key = _hash(prompt)
    if (cached := _cached(path, key)) is not None:
        return WrittenEmail.model_validate(cached)
    if client is None:
        raise RuntimeError(f"{path.name} needs writing but no API client is configured")
    written = client.write(prompt, WrittenEmail)
    _save(path, key, written)
    return written


def write_docx_text(
    client: TextClient | None, case: CaseFacts, extra: ExtraFile, text_dir: Path = TEXT_DIR
) -> WrittenDocument:
    path = text_dir / f"{case.id}__{Path(extra.file).stem}__docx.json"
    prompt = docx_prompt(case, extra)
    key = _hash(prompt)
    if (cached := _cached(path, key)) is not None:
        return WrittenDocument.model_validate(cached)
    if client is None:
        raise RuntimeError(f"{path.name} needs writing but no API client is configured")
    written = client.write(prompt, WrittenDocument)
    _save(path, key, written)
    return written
