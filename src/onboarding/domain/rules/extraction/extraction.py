"""Extraction model built from a DocumentSchema (P3), field validation (D-P4g) and the field
confidence caps (D-P4f, D-P4h)."""

import re
from dataclasses import dataclass

from pydantic import BaseModel, Field, create_model

from onboarding.domain.rules.extraction.document_schema import DocumentSchema, FieldSpec, FieldType
from onboarding.domain.rules.extraction.normalise import normalise

QUOTE_NOT_FOUND_CAP = 0.5  # D-P4f
STILL_INVALID_CAP = 0.3  # D-P4f / D-P4h


class FieldAnswer(BaseModel):
    value: str | None = Field(description="The value exactly as written in the document, or null")
    confidence: float = Field(ge=0, le=1, description="How sure you are, 0 to 1")
    source_quote: str | None = Field(description="The exact text the value was read from, or null")
    page_number: int | None = Field(description="Page the value is on (1-based), or null")


def extraction_model(schema: DocumentSchema, only: list[str] | None = None) -> type[BaseModel]:
    names = only or schema.field_names
    fields = {
        name: (FieldAnswer, Field(description=_describe(schema.field(name)))) for name in names
    }
    return create_model(f"{schema.doc_type.value.title().replace('_', '')}Fields", **fields)


def _describe(spec: FieldSpec) -> str:
    text = spec.description
    if spec.type is FieldType.CHOICE:
        text += f" (one of: {', '.join(spec.choices)} — give the wording used in the document)"
    return text


def _squash(text: str) -> str:
    return re.sub(r"[\s|]+", " ", text).strip().lower()


def _contains(haystack: str | None, needle: str) -> bool:
    if not haystack:
        return False
    return _squash(needle) in _squash(haystack) or re.sub(r"[\s|]", "", needle.lower()) in re.sub(
        r"[\s|]", "", haystack.lower()
    )


@dataclass(frozen=True)
class CheckedField:
    name: str
    answer: FieldAnswer
    normalised: object
    problems: list[str]
    quote_found: bool | None  # None = image pages, not checkable
    page_number: int | None


def check_field(spec: FieldSpec, answer: FieldAnswer, page_texts: dict[int, str]) -> CheckedField:
    """page_texts: Markdown of the document's text pages by page number (empty for images)."""
    problems: list[str] = []
    if answer.value is None or not answer.value.strip():
        if spec.required:
            problems.append("required value not found")
        return CheckedField(spec.name, answer, None, problems, None, answer.page_number)

    normalised = normalise(spec, answer.value)
    if normalised is None:
        problems.append(f"value does not read as a valid {spec.type.value}")

    quote_found: bool | None = None
    page_number = answer.page_number
    if page_texts:
        if not answer.source_quote:
            problems.append("no source quote given")
            quote_found = False
        else:
            if not _contains(answer.source_quote, answer.value):
                problems.append("the source quote does not contain the value")
            hits = [n for n, text in page_texts.items() if _contains(text, answer.source_quote)]
            quote_found = bool(hits)
            if hits:
                page_number = hits[0]
    return CheckedField(spec.name, answer, normalised, problems, quote_found, page_number)


def field_confidence(checked: CheckedField, still_invalid: bool) -> float:
    confidence = max(0.0, min(1.0, checked.answer.confidence))
    if checked.answer.value is None:
        return confidence
    if checked.quote_found is False:
        confidence = min(confidence, QUOTE_NOT_FOUND_CAP)
    if still_invalid:
        confidence = min(confidence, STILL_INVALID_CAP)
    return round(confidence, 3)
