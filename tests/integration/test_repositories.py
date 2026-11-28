"""SQLAlchemy repositories and unit of work (refactor step 4, D-R1, D-R2) against real Postgres.

Each `with uow:` opens a new session on the test connection, so what one block commits is read
back by the next one from the database, not from a session's memory.
"""

import uuid
from datetime import date

import pytest
from sqlalchemy.orm import Session

from onboarding.domain import entities as e
from onboarding.domain.enums import (
    AttachmentStatus,
    ChatRole,
    CheckOutcome,
    CitationKind,
    DecisionAction,
    DocType,
    DocumentStatus,
    EmailStatus,
    FindingSource,
    GateMethod,
    KbKind,
    RequestStatus,
    RiskCategory,
    Severity,
    StepStatus,
    SupplierCategory,
)
from onboarding.domain.exceptions import DuplicateEmail
from onboarding.infrastructure.database.models import EMBEDDING_DIMENSIONS
from onboarding.infrastructure.database.unit_of_work import SqlAlchemyUnitOfWork

pytestmark = pytest.mark.integration


@pytest.fixture
def uow(db_session) -> SqlAlchemyUnitOfWork:
    conn = db_session.connection()
    return SqlAlchemyUnitOfWork(
        lambda: Session(bind=conn, join_transaction_mode="create_savepoint")
    )


def _email(**kw) -> e.Email:
    message_id = kw.pop("message_id", f"<{uuid.uuid4()}@test>")
    return e.Email(
        message_id=message_id, from_address="a@supplier.nl", raw_path="emails/x.eml", **kw
    )


def _case(uow) -> tuple[e.Email, e.OnboardingRequest, e.Attachment]:
    email = _email()
    request = e.OnboardingRequest(email_id=email.id)
    attachment = e.Attachment(
        request_id=request.id, filename="form.pdf", content_type="application/pdf",
        size_bytes=10, sha256="0" * 64, storage_path="k/form.pdf",
    )  # fmt: skip
    with uow:
        uow.emails.add(email)
        uow.requests.add(request)
        uow.requests.add_attachment(attachment)
        uow.commit()
    return email, request, attachment


def test_add_commit_and_read_back(uow):
    email = _email(subject="Onboarding", gate_method=GateMethod.RULES)
    with uow:
        uow.emails.add(email)
        uow.commit()
    with uow:
        stored = uow.emails.get(email.id)
        assert stored == email  # every field round-trips, ids and times included
        assert uow.emails.id_by_message_id(email.message_id) == email.id
        assert uow.emails.get(uuid.uuid4()) is None


def test_leaving_without_commit_rolls_back(uow):
    email = _email()
    with uow:
        uow.emails.add(email)
    with uow:
        assert uow.emails.get(email.id) is None


def test_update_saves_changes_made_to_the_entity(uow):
    email = _email()
    with uow:
        uow.emails.add(email)
        uow.commit()
    with uow:
        stored = uow.emails.get(email.id)
        stored.status, stored.status_reason = EmailStatus.FLAGGED, "unclear"
        uow.emails.update(stored)
        uow.commit()
    with uow:
        assert uow.emails.get(email.id).status is EmailStatus.FLAGGED


def test_a_change_without_update_is_not_saved(uow):
    email = _email()
    with uow:
        uow.emails.add(email)
        uow.commit()
    with uow:
        uow.emails.get(email.id).status = EmailStatus.FAILED
        uow.commit()
    with uow:
        assert uow.emails.get(email.id).status is EmailStatus.RECEIVED


def test_duplicate_message_id_raises_and_keeps_the_rest_of_the_transaction(uow):
    first = _email(message_id="<same@test>")
    with uow:
        uow.emails.add(first)
        uow.commit()
    other = _email()
    with uow:
        uow.emails.add(other)
        with pytest.raises(DuplicateEmail):
            uow.emails.add(_email(message_id="<same@test>"))
        uow.commit()
    with uow:
        assert uow.emails.get(other.id) is not None


def test_claim_is_atomic(uow):
    _, request, _ = _case(uow)
    with uow:
        assert uow.requests.claim(request.id) is True
        assert uow.requests.claim(request.id) is False  # already processing
        uow.commit()
    with uow:
        assert uow.requests.get(request.id).status is RequestStatus.PROCESSING
        assert uow.requests.id_by_email(request.email_id) == request.id


def test_attachments_filter_by_status(uow):
    _, request, attachment = _case(uow)
    with uow:
        attachment.status, attachment.error = AttachmentStatus.FAILED, "broken"
        uow.requests.update_attachment(attachment)
        uow.commit()
    with uow:
        assert [a.id for a in uow.requests.attachments(request.id)] == [attachment.id]
        assert uow.requests.attachments(request.id, statuses=[AttachmentStatus.EXTRACTED]) == []
        assert uow.requests.get_attachment(attachment.id).error == "broken"


def test_pages_documents_and_fields(uow):
    _, request, attachment = _case(uow)
    pages = [e.Page(attachment_id=attachment.id, page_number=n) for n in (2, 1)]
    doc = e.Document(
        request_id=request.id, attachment_id=attachment.id, doc_type=DocType.BANK_LETTER,
        first_page=1, last_page=2, classification_confidence=0.9,
    )  # fmt: skip
    field = e.ExtractedField(
        document_id=doc.id, name="iban", value="NL91ABNA0417164300",
        normalised_value={"iban": "NL91ABNA0417164300"}, confidence=0.95, page_number=1,
    )  # fmt: skip
    with uow:
        for p in pages:
            uow.documents.add_page(p)
        uow.documents.add_document(doc)
        uow.documents.add_field(field)
        uow.commit()
    with uow:
        assert [p.page_number for p in uow.documents.pages(attachment.id)] == [1, 2]
        page = uow.documents.pages(attachment.id)[0]
        page.doc_type = DocType.BANK_LETTER
        uow.documents.update_page(page)
        doc.status = DocumentStatus.EXTRACTED
        uow.documents.update_document(doc)
        stored = uow.documents.get_field(field.id)
        stored.normalised_value["iban"] = "changed in place"  # a copy: not saved without update
        uow.commit()
    with uow:
        assert uow.documents.pages(attachment.id)[0].doc_type is DocType.BANK_LETTER
        assert uow.documents.documents(request.id, statuses=[DocumentStatus.EXTRACTED]) == [doc]
        assert uow.documents.fields(doc.id)[0].normalised_value == {"iban": "NL91ABNA0417164300"}
        stored = uow.documents.get_field(field.id)
        stored.normalised_value["iban"] = "NL02RABO0123456789"
        uow.documents.update_field(stored)
        uow.commit()
    with uow:
        assert uow.documents.get_field(field.id).normalised_value["iban"] == "NL02RABO0123456789"


def test_checks_findings_decisions_and_chat(uow):
    email, request, _ = _case(uow)
    check = e.CheckResult(
        request_id=request.id, check_name="iban_checksum", outcome=CheckOutcome.PASS
    )
    finding = e.Finding(
        request_id=request.id, source=FindingSource.AGENT, risk_category=RiskCategory.FINANCIAL_FRAUD,
        severity=Severity.HIGH, message="New IBAN", citation_kind=CitationKind.POLICY,
        citation_ref="§3.2",
    )  # fmt: skip
    decision = e.Decision(
        action=DecisionAction.APPROVE, officer="Demo", request_id=request.id, email_id=email.id
    )
    message = e.ChatMessage(
        request_id=request.id, role=ChatRole.ASSISTANT, content="Answer",
        citations=[{"kind": "policy", "ref": "§3.2"}],
    )  # fmt: skip
    with uow:
        uow.verification.add_check(check)
        uow.verification.add_finding(finding)
        uow.decisions.add(decision)
        uow.chat.add(message)
        uow.commit()
    with uow:
        assert uow.verification.checks(request.id) == [check]
        assert uow.verification.findings(request.id) == [finding]
        assert uow.decisions.for_request(request.id) == [decision]
        assert uow.chat.for_request(request.id) == [message]
        assert uow.chat.get(message.id).citations == [{"kind": "policy", "ref": "§3.2"}]


def test_suppliers(uow):
    with uow:
        before = uow.suppliers.count()
        supplier = e.Supplier(
            name="Aaaa Test BV", iban="NL91ABNA0417164300", category=SupplierCategory.IT_SERVICES,
            onboarded_on=date(2026, 11, 28),
        )  # fmt: skip
        uow.suppliers.add(supplier)
        uow.commit()
    with uow:
        assert uow.suppliers.count() == before + 1
        assert uow.suppliers.get(supplier.id) == supplier
        names = [s.name for s in uow.suppliers.all()]
        assert names == sorted(names)


def test_knowledge_base_chunks_and_sources(uow):
    vector = [0.0] * EMBEDDING_DIMENSIONS
    chunks = [
        e.KbChunk(
            kind=KbKind.POLICY_SECTION, ref=f"§9.{n}", title="T", text=f"x{n}", embedding=vector
        )
        for n in (1, 2)
    ]
    with uow:
        uow.knowledge.replace_chunks(KbKind.POLICY_SECTION, chunks)
        uow.knowledge.save_source(e.KbSource(kind=KbKind.POLICY_SECTION, sha256="a" * 64))
        uow.commit()
    with uow:
        assert [c.ref for c in uow.knowledge.chunks(KbKind.POLICY_SECTION)] == ["§9.1", "§9.2"]
        one = uow.knowledge.chunk(KbKind.POLICY_SECTION, "§9.2")
        assert one.text == "x2" and one.embedding is None  # read without the vector
        assert uow.knowledge.source(KbKind.POLICY_SECTION).sha256 == "a" * 64
        uow.knowledge.replace_chunks(KbKind.POLICY_SECTION, chunks[:1])
        uow.knowledge.save_source(e.KbSource(kind=KbKind.POLICY_SECTION, sha256="b" * 64))
        uow.commit()
    with uow:
        assert [c.ref for c in uow.knowledge.chunks(KbKind.POLICY_SECTION)] == ["§9.1"]
        assert uow.knowledge.source(KbKind.POLICY_SECTION).sha256 == "b" * 64


def test_steps(uow):
    email, request, _ = _case(uow)
    started = e.PipelineStep(
        email_id=email.id, request_id=request.id, step="read", status=StepStatus.STARTED
    )
    with uow:
        uow.steps.add(started)
        uow.commit()
    with uow:
        step = uow.steps.get(started.id)
        step.status, step.detail = StepStatus.DONE, {"pages": 2}
        uow.steps.update(step)
        uow.commit()
    with uow:
        assert [(s.step, s.status, s.detail) for s in uow.steps.for_email(email.id)] == [
            ("read", StepStatus.DONE, {"pages": 2})
        ]


def test_update_of_an_unstored_entity_fails(uow):
    with uow, pytest.raises(LookupError):
        uow.emails.update(_email())


def test_using_the_repositories_outside_with_fails(uow):
    with pytest.raises(RuntimeError):
        uow.commit()
