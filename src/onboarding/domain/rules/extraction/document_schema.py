"""What a supplier document type is and which fields it carries (T57, D-P4a).

The field definitions live in YAML files (config/document_types/); infrastructure reads them and
hands plain data to DocumentSchema.from_dict, so this module stays pure (T55).
"""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from onboarding.domain.enums import DocType


class FieldType(StrEnum):
    TEXT = "text"
    DATE = "date"  # ISO 8601 after normalisation
    MONEY = "money"  # amount + ISO 4217 currency after normalisation
    COUNTRY = "country"  # ISO 3166-1 alpha-2
    IBAN = "iban"
    BIC = "bic"
    EMAIL = "email"
    PHONE = "phone"
    CHOICE = "choice"  # one of FieldSpec.choices


class FieldSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    type: FieldType
    description: str
    required: bool = False  # missing → "missing value" finding, never guessed
    critical: bool = False  # used by a check or routing rule; low confidence lowers the case
    choices: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _choices_match_type(self) -> "FieldSpec":
        if self.type is FieldType.CHOICE and not self.choices:
            raise ValueError(f"field {self.name!r}: a choice field needs choices")
        if self.type is not FieldType.CHOICE and self.choices:
            raise ValueError(f"field {self.name!r}: only choice fields may list choices")
        return self


class DocumentSchema(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    doc_type: DocType
    title: str
    description: str
    fields: tuple[FieldSpec, ...]

    @model_validator(mode="after")
    def _valid(self) -> "DocumentSchema":
        if self.doc_type is DocType.UNKNOWN:
            raise ValueError("the unknown document type has no schema")
        if not self.fields:
            raise ValueError(f"{self.doc_type}: a schema needs at least one field")
        names = [f.name for f in self.fields]
        duplicates = sorted({n for n in names if names.count(n) > 1})
        if duplicates:
            raise ValueError(f"{self.doc_type}: duplicate field names {duplicates}")
        return self

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DocumentSchema":
        return cls.model_validate(data)

    def field(self, name: str) -> FieldSpec:
        for f in self.fields:
            if f.name == name:
                return f
        raise KeyError(f"{self.doc_type} has no field {name!r}")

    @property
    def field_names(self) -> list[str]:
        return [f.name for f in self.fields]

    @property
    def required_fields(self) -> list[FieldSpec]:
        return [f for f in self.fields if f.required]

    @property
    def critical_fields(self) -> list[FieldSpec]:
        return [f for f in self.fields if f.critical]
