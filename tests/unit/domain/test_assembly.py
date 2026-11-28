"""Request assembly: document slots, assembly findings and the supplier category (D-P4k)."""

from onboarding.domain.enums import (
    AttachmentStatus,
    DocType,
    DocumentStatus,
    RiskCategory,
    SupplierCategory,
)
from onboarding.domain.rules.extraction.assembly import DocInfo, FileInfo, assemble

R, INS, B, U = (
    DocType.REGISTRATION_FORM,
    DocType.INSURANCE_CERTIFICATE,
    DocType.BANK_LETTER,
    DocType.UNKNOWN,
)


def _doc(filename, doc_type, **kw):
    status = DocumentStatus.SKIPPED if doc_type is U else DocumentStatus.EXTRACTED
    return DocInfo(filename, doc_type, status, kw.pop("first", 1), kw.pop("last", 1), **kw)


def test_clean_request_has_no_findings_and_a_category():
    a = assemble(
        [
            FileInfo("r.xlsx", AttachmentStatus.EXTRACTED),
            FileInfo("i.pdf", AttachmentStatus.EXTRACTED),
        ],
        [_doc("r.xlsx", R, category="it_services"), _doc("i.pdf", INS)],
    )
    assert a.findings == [] and a.supplier_category is SupplierCategory.IT_SERVICES
    assert a.slots["registration_form"] == ["r.xlsx p.1"]


def test_every_assembly_finding_rule():
    a = assemble(
        [FileInfo("bad.pdf", AttachmentStatus.FAILED, "no pages"),
         FileInfo("p.docx", AttachmentStatus.UNSUPPORTED, "docx files are not read"),
         FileInfo("x.pdf", AttachmentStatus.EXTRACTED)],
        [_doc("x.pdf", INS, first=1, last=1, missing_required=["policy_number"]),
         _doc("x.pdf", U, first=2, last=2), _doc("x.pdf", INS, first=3, last=3)],
    )  # fmt: skip
    messages = " | ".join(f.message for f in a.findings)
    assert "bad.pdf could not be read" in messages
    assert "p.docx is not a supported type" in messages
    assert "x.pdf p.2 is not a recognised document" in messages
    assert "Required value 'policy_number' not found" in messages
    assert "More than one insurance certificate" in messages
    assert "No registration form found" in messages and a.supplier_category is None
    # missing insurance / bank letter are left to the Phase 5 check (R22)
    assert "bank" not in messages.lower()


def test_no_attachments():
    a = assemble([], [])
    assert [f.risk_category for f in a.findings] == [RiskCategory.COMPLIANCE]
    assert "no attachments" in a.findings[0].message
