"""Officer review (P1): approve / reject / correct_field. Each checks the request state in code,
writes a decision row with the configured officer (B41, R42) and raises ReviewError with a
message the page shows.

Approval adds the supplier to the supplier list and the knowledge base (R40, R43), or updates the
existing supplier the request matched in code (D-P7e). If embedding fails, the approval still
stands; the next `kb load` re-embeds the supplier (D-P7f)."""

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from onboarding.application.kb import KbLoadBlocked, supplier_text
from onboarding.application.steps import record_step
from onboarding.domain.enums import (
    CheckOutcome,
    CitationKind,
    DecisionAction,
    DocType,
    DocumentStatus,
    FindingSource,
    KbKind,
    RequestStatus,
    RiskCategory,
    StepStatus,
    SupplierStatus,
)
from onboarding.domain.interfaces.embedder import Embedder
from onboarding.domain.redaction import contains_iban
from onboarding.domain.rules.review.review import can_act, can_approve, note_required
from onboarding.infrastructure.database.models import (
    CheckResult,
    Decision,
    Document,
    ExtractedField,
    Finding,
    KbChunk,
    OnboardingRequest,
    Supplier,
)


class ReviewError(ValueError):
    """The action is not allowed; the message is shown to the officer."""


def _request(session: Session, request_id: uuid.UUID) -> OnboardingRequest:
    request = session.get(OnboardingRequest, request_id)
    if request is None:
        raise ReviewError("Request not found")
    return request


def _need_note(action: DecisionAction, status: RequestStatus, note: str | None) -> None:
    if note_required(action, status) and not (note and note.strip()):
        what = "approving a High-risk case" if action is DecisionAction.APPROVE else action.value
        raise ReviewError(f"A note is required for {what} (D-P7c)")


def _value(field: ExtractedField | None):
    if field is None:
        return None
    if field.corrected_value is not None:
        return field.corrected_value
    return field.normalised_value if field.normalised_value is not None else field.value


def _fields(
    session: Session, request_id: uuid.UUID, doc_type: DocType
) -> dict[str, ExtractedField]:
    doc = session.scalar(
        select(Document)
        .where(
            Document.request_id == request_id,
            Document.doc_type == doc_type,
            Document.status == DocumentStatus.EXTRACTED,
        )
        .order_by(Document.created_at)
    )
    if doc is None:
        return {}
    return {
        f.name: f
        for f in session.scalars(select(ExtractedField).where(ExtractedField.document_id == doc.id))
    }


def approval_verdict(session: Session, request: OnboardingRequest):
    mandatory_failed = bool(
        session.scalar(
            select(CheckResult.id).where(
                CheckResult.request_id == request.id,
                CheckResult.check_name == "mandatory_documents",
                CheckResult.outcome == CheckOutcome.FAIL,
            )
        )
    )
    form_missing = not _fields(session, request.id, DocType.REGISTRATION_FORM)
    return can_approve(request.status, mandatory_failed, form_missing)


def _matched_supplier(session: Session, request_id: uuid.UUID) -> Supplier | None:
    """The supplier the request matched in code (D-P6b code part, D-P7e)."""
    finding = session.scalar(
        select(Finding).where(
            Finding.request_id == request_id,
            Finding.source == FindingSource.CHECK,
            Finding.risk_category == RiskCategory.DUPLICATE_SUPPLIER,
            Finding.citation_kind == CitationKind.SUPPLIER,
        )
    )
    return session.get(Supplier, uuid.UUID(finding.citation_ref)) if finding else None


def _embed_supplier(session: Session, supplier: Supplier, embedder: Embedder) -> str | None:
    """Adds or replaces the supplier's KB chunk; returns an error text instead of raising (D-P7f)."""
    text = supplier_text(supplier)
    try:
        if contains_iban(f"{supplier.name}\n{text}"):
            raise KbLoadBlocked("supplier chunk contains an IBAN")
        vector = embedder.embed_documents([f"{supplier.name}\n{text}"])[0]
    except Exception as e:  # noqa: BLE001 - the approval must not depend on the provider
        return f"{type(e).__name__}: {e}"
    chunk = session.scalar(
        select(KbChunk).where(KbChunk.kind == KbKind.SUPPLIER, KbChunk.ref == str(supplier.id))
    )
    if chunk is None:
        session.add(
            KbChunk(
                kind=KbKind.SUPPLIER,
                ref=str(supplier.id),
                title=supplier.name,
                text=text,
                embedding=vector,
            )
        )
    else:
        chunk.title, chunk.text, chunk.embedding = supplier.name, text, vector
    return None


def approve(
    session: Session, request_id: uuid.UUID, *, officer: str, note: str | None, embedder: Embedder
) -> Supplier:
    request = _request(session, request_id)
    verdict = approval_verdict(session, request)
    if not verdict.ok:
        raise ReviewError(verdict.reason)
    _need_note(DecisionAction.APPROVE, request.status, note)

    form = _fields(session, request_id, DocType.REGISTRATION_FORM)
    bank = _fields(session, request_id, DocType.BANK_LETTER)
    values = {
        "name": _value(form.get("company_name")),
        "registration_number": _value(form.get("registration_number")),
        "vat_number": _value(form.get("vat_number")),
        "country": _value(form.get("country")),
        "category": request.supplier_category,
        "iban": _value(bank.get("iban")) or _value(form.get("iban")),
        "account_holder": _value(bank.get("account_holder")) or _value(form.get("company_name")),
    }
    supplier = _matched_supplier(session, request_id)
    if supplier is not None:  # D-P7e: same company — update, old values into the note
        old = {k: getattr(supplier, k) for k in values}
        changed = {k: (old[k], v) for k, v in values.items() if v is not None and v != old[k]}
        for k, (_, v) in changed.items():
            setattr(supplier, k, v)
        supplier.source_request_id = request_id
        history = "; ".join(f"{k}: {o} → {n}" for k, (o, n) in changed.items()) or "no changes"
        note = f"{note.strip() + ' — ' if note else ''}Updated existing supplier {supplier.name} ({history})"
    else:
        supplier = Supplier(
            **{k: v for k, v in values.items() if v is not None},
            status=SupplierStatus.ACTIVE,
            onboarded_on=date.today(),
            source_request_id=request_id,
        )
        session.add(supplier)
    session.flush()

    request.status = RequestStatus.APPROVED
    session.add(
        Decision(
            email_id=request.email_id,
            request_id=request_id,
            action=DecisionAction.APPROVE,
            officer=officer,
            note=note,
        )
    )
    session.commit()

    error = _embed_supplier(session, supplier, embedder)
    record_step(
        session, email_id=request.email_id, request_id=request_id, step="approved",
        status=StepStatus.DONE if error is None else StepStatus.FAILED,
        detail={"officer": officer, "supplier": supplier.name, "supplier_id": str(supplier.id),
                "knowledge_base": "updated" if error is None else f"not updated, retried by next kb load: {error}"},
    )  # fmt: skip
    return supplier


def reject(session: Session, request_id: uuid.UUID, *, officer: str, note: str | None) -> None:
    request = _request(session, request_id)
    act = can_act(request.status)
    if not act.ok:
        raise ReviewError(act.reason)
    _need_note(DecisionAction.REJECT, request.status, note)
    request.status = RequestStatus.REJECTED
    session.add(
        Decision(
            email_id=request.email_id,
            request_id=request_id,
            action=DecisionAction.REJECT,
            officer=officer,
            note=note,
        )
    )
    session.commit()
    record_step(session, email_id=request.email_id, request_id=request_id, step="rejected",
                detail={"officer": officer, "note": note})  # fmt: skip


def correct_field(
    session: Session,
    request_id: uuid.UUID,
    field_id: uuid.UUID,
    *,
    officer: str,
    value: str,
    note: str | None,
) -> ExtractedField:
    """D-P7d, B35: any field (also one that was null), while the request is open; the original
    value is kept; checks, confidence and queue are not re-run."""
    request = _request(session, request_id)
    act = can_act(request.status)
    if not act.ok:
        raise ReviewError(act.reason)
    _need_note(DecisionAction.CORRECT, request.status, note)
    field = session.get(ExtractedField, field_id)
    if field is None or session.get(Document, field.document_id).request_id != request_id:
        raise ReviewError("Field not found on this request")
    if not value.strip():
        raise ReviewError("Enter the corrected value")
    previous = field.corrected_value if field.corrected_value is not None else field.value
    field.corrected_value = value.strip()
    field.corrected_by = officer
    field.corrected_at = datetime.now(UTC)
    field.correction_note = note
    session.add(Decision(
        email_id=request.email_id, request_id=request_id, action=DecisionAction.CORRECT, officer=officer,
        note=f"{field.name}: {previous!r} → {value.strip()!r} — {note}",
    ))  # fmt: skip
    session.commit()
    return field
