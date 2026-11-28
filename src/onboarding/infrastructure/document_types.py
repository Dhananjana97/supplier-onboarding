"""Reads the document-type YAML files into domain DocumentSchema objects (T57)."""

from functools import lru_cache
from pathlib import Path

import yaml

from onboarding.domain.enums import DocType
from onboarding.domain.rules.extraction.document_schema import DocumentSchema
from onboarding.infrastructure.config import get_settings


def load_document_schemas(directory: Path | str) -> dict[DocType, DocumentSchema]:
    directory = Path(directory)
    schemas: dict[DocType, DocumentSchema] = {}
    for path in sorted(directory.glob("*.yaml")):
        data = yaml.safe_load(path.read_text())
        try:
            schema = DocumentSchema.from_dict(data)
        except ValueError as e:
            raise ValueError(f"{path.name}: {e}") from e
        if schema.doc_type in schemas:
            raise ValueError(f"{path.name}: second schema for {schema.doc_type}")
        schemas[schema.doc_type] = schema
    missing = {t for t in DocType if t is not DocType.UNKNOWN} - schemas.keys()
    if missing:
        raise ValueError(f"no schema for {sorted(missing)} in {directory}")
    return schemas


@lru_cache
def get_document_schemas() -> dict[DocType, DocumentSchema]:
    return load_document_schemas(get_settings().document_types_dir)
