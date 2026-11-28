"""A routed case built straight into the in-memory unit of work, for use-case unit tests."""

import pytest

from onboarding.domain import entities as e
from onboarding.domain.enums import (
    AttachmentStatus,
    CheckOutcome,
    DocType,
    DocumentStatus,
    RequestStatus,
    SupplierCategory,
)
from tests.fakes import InMemoryUnitOfWork

FORM = {
    "company_name": "Lumen Data Systems B.V.", "registration_number": "74120385",
    "vat_number": "NL859201734B01", "country": "NL", "iban": "NL61NHVB0417290531",
}  # fmt: skip
BANK = {"account_holder": "Lumen Data Systems B.V.", "iban": "NL61NHVB0417290531"}


def build_case(
    uow: InMemoryUnitOfWork,
    *,
    status: RequestStatus = RequestStatus.FAST_TRACK,
    bank_letter: bool = True,
    mandatory_failed: bool = False,
) -> e.OnboardingRequest:
    """Stores an email, its request (in `status`) with a registration form and, if asked, a
    bank letter, each with high-confidence fields, and the mandatory-documents check."""
    email = e.Email(message_id="<case@test>", from_address="anna@lumen.nl", raw_path="emails/x")
    request = e.OnboardingRequest(
        email_id=email.id, status=status, supplier_category=SupplierCategory.IT_SERVICES,
        confidence_score=100,
    )  # fmt: skip
    with uow:
        uow.emails.add(email)
        uow.requests.add(request)
        docs = [(DocType.REGISTRATION_FORM, "form.pdf", FORM)]
        if bank_letter:
            docs.append((DocType.BANK_LETTER, "bank.pdf", BANK))
        for doc_type, filename, values in docs:
            att = e.Attachment(
                request_id=request.id, filename=filename, content_type="application/pdf",
                size_bytes=1, sha256="0" * 64, storage_path=filename,
                status=AttachmentStatus.EXTRACTED,
            )  # fmt: skip
            doc = e.Document(
                request_id=request.id, attachment_id=att.id, doc_type=doc_type, first_page=1,
                last_page=1, classification_confidence=0.98, status=DocumentStatus.EXTRACTED,
            )  # fmt: skip
            uow.requests.add_attachment(att)
            uow.documents.add_document(doc)
            for name, value in values.items():
                uow.documents.add_field(
                    e.ExtractedField(
                        document_id=doc.id,
                        name=name,
                        value=value,
                        normalised_value=value,
                        confidence=0.97,
                    )
                )
        uow.verification.add_check(
            e.CheckResult(
                request_id=request.id, check_name="mandatory_documents",
                outcome=CheckOutcome.FAIL if mandatory_failed else CheckOutcome.PASS,
            )
        )  # fmt: skip
        uow.commit()
    return request


@pytest.fixture
def uow() -> InMemoryUnitOfWork:
    return InMemoryUnitOfWork()
