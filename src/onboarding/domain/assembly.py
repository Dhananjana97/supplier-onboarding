"""Request assembly (D-P4k): which findings the assembly step raises, and the supplier category.

Missing insurance certificate / bank letter are left to the Phase 5 mandatory-documents check
(R22), so no finding is raised twice.
"""

from dataclasses import dataclass, field

from onboarding.domain.enums import (
    AttachmentStatus,
    DocType,
    DocumentStatus,
    RiskCategory,
    Severity,
    SupplierCategory,
)

LABEL = {
    DocType.REGISTRATION_FORM: "registration form",
    DocType.INSURANCE_CERTIFICATE: "insurance certificate",
    DocType.BANK_LETTER: "bank confirmation letter",
    DocType.UNKNOWN: "unknown document",
}


@dataclass(frozen=True)
class FileInfo:
    filename: str
    status: AttachmentStatus
    error: str | None = None


@dataclass(frozen=True)
class DocInfo:
    filename: str
    doc_type: DocType
    status: DocumentStatus
    first_page: int
    last_page: int
    missing_required: list[str] = field(default_factory=list)
    category: str | None = None  # normalised supplier_category (registration form only)
    pages_over_cap: int = 0


@dataclass(frozen=True)
class AssemblyFinding:
    risk_category: RiskCategory
    severity: Severity
    message: str
    citation_ref: str | None = None  # file and pages


@dataclass(frozen=True)
class Assembly:
    findings: list[AssemblyFinding]
    supplier_category: SupplierCategory | None
    slots: dict[str, list[str]]  # doc type → ["file p.1-2", ...]


def _pages(d: DocInfo) -> str:
    pages = (
        f"p.{d.first_page}" if d.first_page == d.last_page else f"p.{d.first_page}-{d.last_page}"
    )
    return f"{d.filename} {pages}"


def assemble(files: list[FileInfo], docs: list[DocInfo]) -> Assembly:
    findings: list[AssemblyFinding] = []
    if not files:
        findings.append(AssemblyFinding(
            RiskCategory.COMPLIANCE, Severity.HIGH, "The email had no attachments (R3, B40)"
        ))  # fmt: skip
    for f in files:
        if f.status is AttachmentStatus.FAILED:
            findings.append(AssemblyFinding(
                RiskCategory.DATA_QUALITY, Severity.MEDIUM,
                f"File {f.filename} could not be read: {f.error}", f.filename,
            ))  # fmt: skip
        elif f.status is AttachmentStatus.UNSUPPORTED:
            findings.append(AssemblyFinding(
                RiskCategory.DATA_QUALITY, Severity.MEDIUM,
                f"File {f.filename} is not a supported type: {f.error}", f.filename,
            ))  # fmt: skip

    slots: dict[str, list[str]] = {t.value: [] for t in DocType}
    for d in docs:
        slots[d.doc_type.value].append(_pages(d))
        if d.doc_type is DocType.UNKNOWN:
            findings.append(AssemblyFinding(
                RiskCategory.DATA_QUALITY, Severity.LOW,
                f"{_pages(d)} is not a recognised document", _pages(d),
            ))  # fmt: skip
        for name in d.missing_required:
            findings.append(AssemblyFinding(
                RiskCategory.DATA_QUALITY, Severity.MEDIUM,
                f"Required value '{name}' not found in the {LABEL[d.doc_type]}", _pages(d),
            ))  # fmt: skip
        if d.pages_over_cap:
            findings.append(AssemblyFinding(
                RiskCategory.DATA_QUALITY, Severity.MEDIUM,
                f"{d.pages_over_cap} page(s) of the {LABEL[d.doc_type]} were not read "
                "(page limit per document)", _pages(d),
            ))  # fmt: skip

    for doc_type in (DocType.REGISTRATION_FORM, DocType.INSURANCE_CERTIFICATE, DocType.BANK_LETTER):
        if len(slots[doc_type.value]) > 1:
            findings.append(AssemblyFinding(
                RiskCategory.DATA_QUALITY, Severity.MEDIUM,
                f"More than one {LABEL[doc_type]} found ({'; '.join(slots[doc_type.value])}); "
                "all are kept (B33)",
            ))  # fmt: skip

    forms = [d for d in docs if d.doc_type is DocType.REGISTRATION_FORM]
    category = next((d.category for d in forms if d.category), None)
    if files and not forms:
        findings.append(AssemblyFinding(
            RiskCategory.COMPLIANCE, Severity.HIGH,
            "No registration form found: supplier category unknown, category-dependent checks "
            "will be skipped (B34)",
        ))  # fmt: skip
    return Assembly(findings, SupplierCategory(category) if category else None, slots)
