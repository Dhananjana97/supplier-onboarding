"""DocumentSchema validation rules (T57)."""

import pytest
from pydantic import ValidationError

from onboarding.domain.rules.extraction.document_schema import DocumentSchema


def _schema(**overrides):
    data = {
        "doc_type": "bank_letter",
        "title": "Bank letter",
        "description": "d",
        "fields": [{"name": "iban", "type": "iban", "description": "d", "required": True}],
    }
    data.update(overrides)
    return data


def test_duplicate_field_names_are_rejected():
    field = {"name": "iban", "type": "iban", "description": "d"}
    with pytest.raises(ValidationError, match="duplicate"):
        DocumentSchema.from_dict(_schema(fields=[field, field]))


def test_choice_field_needs_choices_and_others_may_not_have_them():
    with pytest.raises(ValidationError, match="needs choices"):
        DocumentSchema.from_dict(
            _schema(fields=[{"name": "c", "type": "choice", "description": "d"}])
        )
    with pytest.raises(ValidationError, match="only choice"):
        DocumentSchema.from_dict(
            _schema(fields=[{"name": "c", "type": "text", "description": "d", "choices": ["a"]}])
        )


def test_unknown_type_and_unknown_keys_are_rejected():
    with pytest.raises(ValidationError):
        DocumentSchema.from_dict(_schema(doc_type="unknown"))
    with pytest.raises(ValidationError):
        DocumentSchema.from_dict(_schema(colour="red"))
