"""A supplier on the supplier list: loaded from the manager's list or added on approval."""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime

from onboarding.domain.entities._base import new_id, now
from onboarding.domain.enums import SupplierCategory, SupplierStatus


@dataclass(kw_only=True)
class Supplier:
    name: str
    registration_number: str | None = None
    vat_number: str | None = None
    country: str | None = None  # ISO 3166-1 alpha-2
    category: SupplierCategory | None = None
    iban: str | None = None
    account_holder: str | None = None
    status: SupplierStatus = SupplierStatus.ACTIVE
    onboarded_on: date | None = None
    source_request_id: uuid.UUID | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime = field(default_factory=now)
