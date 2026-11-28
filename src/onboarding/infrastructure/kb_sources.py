"""Reads the knowledge-base source files and the policy rules (D-P5e, P3). Files are read, never
imported, so the rule "src never imports sample_data" holds."""

import csv
from functools import lru_cache
from pathlib import Path

import yaml

from onboarding.domain.checks.base import PolicyRules
from onboarding.infrastructure.config import get_settings


def read_policy(path: Path | str) -> str:
    return Path(path).read_text()


def read_suppliers(path: Path | str) -> list[dict[str, str]]:
    with Path(path).open(newline="") as f:
        return [dict(row) for row in csv.DictReader(f)]


def load_policy_rules(path: Path | str) -> PolicyRules:
    data = yaml.safe_load(Path(path).read_text())
    rules = PolicyRules(
        currency=data["currency"],
        minimum_cover={k: int(v) for k, v in data["minimum_cover"].items()},
        insurance_valid_days_ahead=int(data["insurance_valid_days_ahead"]),
    )
    if "default" not in rules.minimum_cover:
        raise ValueError(f"{path}: minimum_cover needs a 'default'")
    return rules


@lru_cache
def get_policy_rules() -> PolicyRules:
    return load_policy_rules(get_settings().policy_rules)
