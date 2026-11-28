"""Reads the gate keywords (P5)."""

from functools import lru_cache
from pathlib import Path

import yaml

from onboarding.infrastructure.config import get_settings


def load_keywords(path: Path | str) -> list[str]:
    data = yaml.safe_load(Path(path).read_text()) or {}
    keywords = [str(k) for k in data.get("keywords", []) if str(k).strip()]
    if not keywords:
        raise ValueError(f"{path}: no gate keywords")
    return keywords


@lru_cache
def get_keywords() -> list[str]:
    return load_keywords(get_settings().gate_config)
