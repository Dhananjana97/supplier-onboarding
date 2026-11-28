"""Data model (D-P1d, T56): every table can be saved and read back against real Postgres."""

from datetime import date

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DataError, IntegrityError, StatementError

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
    KbKind,
    RequestStatus,
    RiskCategory,
    Severity,
    StepStatus,
    SupplierCategory,
    SupplierStatus,
)
from onboarding.infrastructure.database.models import (
    Attachment,
    ChatMessage,
    CheckResult,
    Decision,
    Document,
    Email,
    ExtractedField,
    Finding,
    KbChunk,
    OnboardingRequest,
    Page,
    PipelineStep,
    Supplier,
)
from tests.fakes import FakeEmbedder

pytestmark = pytest.mark.integration


def _email(message_id: str = "<m1@example.com>") -> Email:
    return Email(
        message_id=message_id,
        from_address="supplier@example.com",
        to_address="onboarding@company.test",
        subject="New supplier registration",
        raw_path="emails/m1.eml",
    )


def _full_request(session) -> OnboardingRequest:
    email = _email()
    req = OnboardingRequest(email=email, supplier_category=SupplierCategory.LOGISTICS)
    att = Attachment(
        filename="docs.pdf",
        content_type="application/pdf",
        size_bytes=1234,
        sha256="a" * 64,
        storage_path="attachments/docs.pdf",
    )
    att.pages = [
        Page(
            page_number=1,
            markdown="# Registration",
            doc_type=DocType.REGISTRATION_FORM,
            classification_confidence=0.97,
            classification_reason="title",
        ),
        Page(page_number=2, markdown="# Insurance", doc_type=DocType.INSURANCE_CERTIFICATE),
    ]
    req.attachments = [att]
    doc = Document(attachment=att, doc_type=DocType.REGISTRATION_FORM, first_page=1, last_page=1)
    doc.fields = [
        ExtractedField(
            name="company_name",
            value="Acme BV",
            normalised_value={"v": "Acme BV"},
            confidence=0.95,
            source_quote="Company: Acme BV",
            page_number=1,
        ),
    ]
    req.documents = [doc]
    req.check_results = [CheckResult(check_name="iban_checksum", outcome=CheckOutcome.PASS)]
    req.findings = [
        Finding(
            source=FindingSource.AGENT,
            risk_category=RiskCategory.COMPLIANCE,
            severity=Severity.MEDIUM,
            message="Cover below §4.2 minimum",
            citation_kind=CitationKind.POLICY,
            citation_ref="§4.2",
            citation_text="Logistics suppliers need EUR 2M cover.",
        ),
    ]
    req.chat_messages = [ChatMessage(role=ChatRole.OFFICER, content="Why?")]
    session.add(req)
    session.add(
        PipelineStep(
            email=email,
            request=req,
            step="gate",
            status=StepStatus.DONE,
            detail={"method": "rules"},
        )
    )
    session.add(Decision(request=req, action=DecisionAction.APPROVE, officer="Demo Officer"))
    session.commit()
    return req


def test_full_request_graph_round_trips(db_session):
    req_id = _full_request(db_session).id
    db_session.expire_all()

    req = db_session.get(OnboardingRequest, req_id)
    assert req.status is RequestStatus.PENDING  # default
    assert req.email.status is EmailStatus.RECEIVED
    assert req.created_at is not None and req.updated_at is not None
    att = req.attachments[0]
    assert att.status is AttachmentStatus.STORED
    assert [p.page_number for p in att.pages] == [1, 2]
    doc = req.documents[0]
    assert doc.status is DocumentStatus.PENDING
    assert doc.fields[0].normalised_value == {"v": "Acme BV"}
    assert req.check_results[0].outcome is CheckOutcome.PASS
    assert req.findings[0].citation_ref == "§4.2"
    assert req.chat_messages[0].role is ChatRole.OFFICER
    assert req.steps[0].detail == {"method": "rules"}
    assert req.decisions[0].action is DecisionAction.APPROVE


def test_status_columns_store_the_enum_value_as_text(db_session):
    req = _full_request(db_session)
    raw = db_session.execute(
        text("SELECT status FROM onboarding_request WHERE id = :id"), {"id": req.id}
    ).scalar()
    assert raw == "pending"


def test_message_id_is_unique(db_session):
    db_session.add(_email("<dup@example.com>"))
    db_session.commit()
    db_session.add(_email("<dup@example.com>"))
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_one_request_per_email(db_session):
    email = _email()
    db_session.add_all([OnboardingRequest(email=email), OnboardingRequest(email=email)])
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_deleting_a_request_cascades_to_its_children(db_session):
    req = _full_request(db_session)
    db_session.query(PipelineStep).delete()
    db_session.query(Decision).delete()
    db_session.delete(req)
    db_session.commit()
    for model in (Attachment, Page, Document, ExtractedField, CheckResult, Finding, ChatMessage):
        assert db_session.scalar(select(model).limit(1)) is None, model.__name__


def test_supplier_round_trips(db_session):
    s = Supplier(
        name="Acme BV",
        registration_number="12345678",
        vat_number="NL123456789B01",
        country="NL",
        category=SupplierCategory.IT_SERVICES,
        iban="NL91ABNA0417164300",
        account_holder="Acme BV",
        onboarded_on=date(2025, 3, 1),
    )
    db_session.add(s)
    db_session.commit()
    db_session.expire_all()
    got = db_session.scalar(select(Supplier).where(Supplier.iban == "NL91ABNA0417164300"))
    assert got.status is SupplierStatus.ACTIVE
    assert got.onboarded_on == date(2025, 3, 1)


def test_kb_chunk_stores_1536_dim_vector_and_ranks_by_distance(db_session):
    emb = FakeEmbedder()
    texts = ["insurance cover minimum", "bank account change", "restricted countries"]
    for t, v in zip(texts, emb.embed_documents(texts), strict=True):
        db_session.add(KbChunk(kind=KbKind.POLICY_SECTION, ref=t[:10], text=t, embedding=v))
    db_session.commit()

    query = emb.embed_query("bank account change")
    nearest = db_session.scalar(
        select(KbChunk).order_by(KbChunk.embedding.cosine_distance(query)).limit(1)
    )
    assert nearest.text == "bank account change"
    assert len(nearest.embedding) == 1536


def test_kb_chunk_rejects_wrong_dimension(db_session):
    db_session.add(KbChunk(kind=KbKind.SUPPLIER, ref="s1", text="x", embedding=[0.1] * 512))
    with pytest.raises((DataError, StatementError)):
        db_session.flush()
