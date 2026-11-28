"""Officer review (P1): approve / reject / correct_field. Each checks the request state in code,
writes a decision row with the configured officer (B41, R42) and raises ReviewError with a
message the page shows.

Approval adds the supplier to the supplier list and the knowledge base (R40, R43), or updates the
existing supplier the request matched in code (D-P7e). If embedding fails, the approval still
stands; the next `kb load` re-embeds the supplier (D-P7f)."""

import uuid
from datetime import UTC, date, datetime

from onboarding.application.steps import record_step
from onboarding.application.use_cases.load_knowledge_base import KbLoadBlocked, supplier_text
from onboarding.domain.entities import (
    Decision,
    ExtractedField,
    KbChunk,
    OnboardingRequest,
    Supplier,
)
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
from onboarding.domain.interfaces.unit_of_work import UnitOfWork
from onboarding.domain.redaction import contains_iban
from onboarding.domain.rules.review.review import can_act, can_approve, note_required


class ReviewError(ValueError):
    """The action is not allowed; the message is shown to the officer."""


def _request(uow: UnitOfWork, request_id: uuid.UUID) -> OnboardingRequest:
    request = uow.requests.get(request_id)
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


def _fields(uow: UnitOfWork, request_id: uuid.UUID, doc_type: DocType) -> dict[str, ExtractedField]:
    """Fields of the first extracted document of this type."""
    doc = next(
        (
            d
            for d in uow.documents.documents(request_id, statuses=[DocumentStatus.EXTRACTED])
            if d.doc_type is doc_type
        ),
        None,
    )
    if doc is None:
        return {}
    return {f.name: f for f in uow.documents.fields(doc.id)}


def approval_verdict(uow: UnitOfWork, request: OnboardingRequest):
    mandatory_failed = any(
        c.check_name == "mandatory_documents" and c.outcome is CheckOutcome.FAIL
        for c in uow.verification.checks(request.id)
    )
    form_missing = not _fields(uow, request.id, DocType.REGISTRATION_FORM)
    return can_approve(request.status, mandatory_failed, form_missing)


def approval_status(uow: UnitOfWork, request_id: uuid.UUID):
    """Whether the officer may approve now, and why not (shown on the case page)."""
    with uow:
        return approval_verdict(uow, _request(uow, request_id))


def _matched_supplier(uow: UnitOfWork, request_id: uuid.UUID) -> Supplier | None:
    """The supplier the request matched in code (D-P6b code part, D-P7e)."""
    finding = next(
        (
            f
            for f in uow.verification.findings(request_id)
            if f.source is FindingSource.CHECK
            and f.risk_category is RiskCategory.DUPLICATE_SUPPLIER
            and f.citation_kind is CitationKind.SUPPLIER
        ),
        None,
    )
    return uow.suppliers.get(uuid.UUID(finding.citation_ref)) if finding else None


def _embed_supplier(uow: UnitOfWork, supplier: Supplier, embedder: Embedder) -> str | None:
    """Adds or replaces the supplier's KB chunk; returns an error text instead of raising (D-P7f)."""
    text = supplier_text(supplier)
    try:
        if contains_iban(f"{supplier.name}\n{text}"):
            raise KbLoadBlocked("supplier chunk contains an IBAN")
        vector = embedder.embed_documents([f"{supplier.name}\n{text}"])[0]
    except Exception as e:  # noqa: BLE001 - the approval must not depend on the provider
        return f"{type(e).__name__}: {e}"
    chunk = uow.knowledge.chunk(KbKind.SUPPLIER, str(supplier.id))
    if chunk is None:
        uow.knowledge.add_chunk(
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
        uow.knowledge.update_chunk(chunk)
    return None


def approve(
    uow: UnitOfWork, request_id: uuid.UUID, *, officer: str, note: str | None, embedder: Embedder
) -> Supplier:
    with uow:
        request = _request(uow, request_id)
        verdict = approval_verdict(uow, request)
        if not verdict.ok:
            raise ReviewError(verdict.reason)
        _need_note(DecisionAction.APPROVE, request.status, note)

        form = _fields(uow, request_id, DocType.REGISTRATION_FORM)
        bank = _fields(uow, request_id, DocType.BANK_LETTER)
        values = {
            "name": _value(form.get("company_name")),
            "registration_number": _value(form.get("registration_number")),
            "vat_number": _value(form.get("vat_number")),
            "country": _value(form.get("country")),
            "category": request.supplier_category,
            "iban": _value(bank.get("iban")) or _value(form.get("iban")),
            "account_holder": _value(bank.get("account_holder"))
            or _value(form.get("company_name")),
        }
        supplier = _matched_supplier(uow, request_id)
        if supplier is not None:  # D-P7e: same company — update, old values into the note
            old = {k: getattr(supplier, k) for k in values}
            changed = {k: (old[k], v) for k, v in values.items() if v is not None and v != old[k]}
            for k, (_, v) in changed.items():
                setattr(supplier, k, v)
            supplier.source_request_id = request_id
            uow.suppliers.update(supplier)
            history = "; ".join(f"{k}: {o} → {n}" for k, (o, n) in changed.items()) or "no changes"
            note = f"{note.strip() + ' — ' if note else ''}Updated existing supplier {supplier.name} ({history})"
        else:
            supplier = Supplier(
                **{k: v for k, v in values.items() if v is not None},
                status=SupplierStatus.ACTIVE,
                onboarded_on=date.today(),
                source_request_id=request_id,
            )
            uow.suppliers.add(supplier)

        request.status = RequestStatus.APPROVED
        uow.requests.update(request)
        uow.decisions.add(
            Decision(
                email_id=request.email_id,
                request_id=request_id,
                action=DecisionAction.APPROVE,
                officer=officer,
                note=note,
            )
        )
        uow.commit()

        error = _embed_supplier(uow, supplier, embedder)
        record_step(
            uow, email_id=request.email_id, request_id=request_id, step="approved",
            status=StepStatus.DONE if error is None else StepStatus.FAILED,
            detail={"officer": officer, "supplier": supplier.name, "supplier_id": str(supplier.id),
                    "knowledge_base": "updated" if error is None else f"not updated, retried by next kb load: {error}"},
        )  # fmt: skip
    return supplier


def reject(uow: UnitOfWork, request_id: uuid.UUID, *, officer: str, note: str | None) -> None:
    with uow:
        request = _request(uow, request_id)
        act = can_act(request.status)
        if not act.ok:
            raise ReviewError(act.reason)
        _need_note(DecisionAction.REJECT, request.status, note)
        request.status = RequestStatus.REJECTED
        uow.requests.update(request)
        uow.decisions.add(
            Decision(
                email_id=request.email_id,
                request_id=request_id,
                action=DecisionAction.REJECT,
                officer=officer,
                note=note,
            )
        )
        uow.commit()
        record_step(uow, email_id=request.email_id, request_id=request_id, step="rejected",
                    detail={"officer": officer, "note": note})  # fmt: skip


def correct_field(
    uow: UnitOfWork,
    request_id: uuid.UUID,
    field_id: uuid.UUID,
    *,
    officer: str,
    value: str,
    note: str | None,
) -> ExtractedField:
    """D-P7d, B35: any field (also one that was null), while the request is open; the original
    value is kept; checks, confidence and queue are not re-run."""
    with uow:
        request = _request(uow, request_id)
        act = can_act(request.status)
        if not act.ok:
            raise ReviewError(act.reason)
        _need_note(DecisionAction.CORRECT, request.status, note)
        field = uow.documents.get_field(field_id)
        if field is None or uow.documents.get_document(field.document_id).request_id != request_id:
            raise ReviewError("Field not found on this request")
        if not value.strip():
            raise ReviewError("Enter the corrected value")
        previous = field.corrected_value if field.corrected_value is not None else field.value
        field.corrected_value = value.strip()
        field.corrected_by = officer
        field.corrected_at = datetime.now(UTC)
        field.correction_note = note
        uow.documents.update_field(field)
        uow.decisions.add(Decision(
            email_id=request.email_id, request_id=request_id, action=DecisionAction.CORRECT, officer=officer,
            note=f"{field.name}: {previous!r} → {value.strip()!r} — {note}",
        ))  # fmt: skip
        uow.commit()
    return field
