"""Verification results for a request: the code checks (Policy §3, §4) and the findings."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from onboarding.domain.entities._base import new_id, now
from onboarding.domain.enums import (
    CheckOutcome,
    CitationKind,
    FindingSource,
    RiskCategory,
    Severity,
)


@dataclass(kw_only=True)
class CheckResult:
    request_id: uuid.UUID
    check_name: str
    outcome: CheckOutcome
    detail: str | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime = field(default_factory=now)


@dataclass(kw_only=True)
class Finding:
    request_id: uuid.UUID
    source: FindingSource
    risk_category: RiskCategory
    severity: Severity
    message: str
    citation_kind: CitationKind | None = None
    citation_ref: str | None = None
    citation_text: str | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime = field(default_factory=now)
