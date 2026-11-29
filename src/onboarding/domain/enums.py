"""Status values and categories used across the system (data model, D-P1d).

Pure Python: the database stores these values as strings.
"""

from enum import StrEnum


class EmailStatus(StrEnum):
    RECEIVED = "received"
    ONBOARDING = "onboarding"
    NOT_ONBOARDING = "not_onboarding"  # B31
    FLAGGED = "flagged"  # B32: waits for the officer
    FAILED = "failed"


class GateMethod(StrEnum):
    RULES = "rules"  # no longer written (T66 revised 29 Nov); kept for rows gated before that
    LLM = "llm"
    OFFICER = "officer"  # officer decided a flagged email


class RequestStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    FAST_TRACK = "fast_track"  # "Verified – awaiting sign-off"
    NEEDS_ATTENTION = "needs_attention"
    HIGH_RISK = "high_risk"
    APPROVED = "approved"
    REJECTED = "rejected"
    FAILED = "failed"


class ConfidenceLevel(StrEnum):
    HIGH = "high"
    LOW = "low"


class AttachmentStatus(StrEnum):
    STORED = "stored"
    EXTRACTING = "extracting"
    EXTRACTED = "extracted"
    UNSUPPORTED = "unsupported"
    FAILED = "failed"


class DocType(StrEnum):
    REGISTRATION_FORM = "registration_form"
    INSURANCE_CERTIFICATE = "insurance_certificate"
    BANK_LETTER = "bank_letter"
    UNKNOWN = "unknown"


class DocumentStatus(StrEnum):
    PENDING = "pending"
    EXTRACTED = "extracted"
    FAILED = "failed"
    SKIPPED = "skipped"  # D-P4e: unknown document, listed but not extracted


class SupplierCategory(StrEnum):  # B3
    RAW_MATERIALS = "raw_materials"
    LOGISTICS = "logistics"
    IT_SERVICES = "it_services"
    ON_SITE_CONTRACTORS = "on_site_contractors"


class SupplierStatus(StrEnum):
    ACTIVE = "active"
    INACTIVE = "inactive"


class CheckOutcome(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    SKIPPED = "skipped"  # B34: category unknown


class FindingSource(StrEnum):
    CHECK = "check"
    AGENT = "agent"
    ASSEMBLY = "assembly"


class RiskCategory(StrEnum):  # B18b (geopolitical dropped, B37)
    COMPLIANCE = "compliance"
    FINANCIAL_FRAUD = "financial_fraud"
    DUPLICATE_SUPPLIER = "duplicate_supplier"
    DATA_QUALITY = "data_quality"


class Severity(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class CitationKind(StrEnum):
    POLICY = "policy"
    SUPPLIER = "supplier"
    DOCUMENT = "document"


class StepStatus(StrEnum):
    STARTED = "started"
    DONE = "done"
    FAILED = "failed"


class DecisionAction(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"
    CORRECT = "correct"
    MARK_ONBOARDING = "mark_onboarding"
    MARK_NOT_ONBOARDING = "mark_not_onboarding"


class KbKind(StrEnum):
    POLICY_SECTION = "policy_section"
    SUPPLIER = "supplier"


class ChatRole(StrEnum):
    OFFICER = "officer"
    ASSISTANT = "assistant"
