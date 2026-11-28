"""verify_request (Phase 6): possible duplicates → bank-detail change → verification agent →
confidence → routing. The request's status becomes its queue (R36: routing in code)."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from onboarding.application.agent import AgentFailed, run_agent
from onboarding.application.kb import policy_section
from onboarding.application.steps import step
from onboarding.application.tools import ToolContext, all_tools
from onboarding.domain.enums import (
    AttachmentStatus,
    CheckOutcome,
    CitationKind,
    DocType,
    DocumentStatus,
    FindingSource,
    KbKind,
    RiskCategory,
    Severity,
)
from onboarding.domain.interfaces.embedder import Embedder
from onboarding.domain.interfaces.llm import LLM
from onboarding.domain.rules.extraction.document_schema import DocumentSchema
from onboarding.domain.rules.verification.agent_findings import validate_findings
from onboarding.domain.rules.verification.bank_change import find_bank_changes
from onboarding.domain.rules.verification.confidence import ConfidenceRules, Signals, score
from onboarding.domain.rules.verification.duplicates import (
    KnownSupplier,
    RequestIdentity,
    find_duplicates,
)
from onboarding.domain.rules.verification.routing import RouteFinding, RouteSignals, route
from onboarding.infrastructure.database.models import (
    Attachment,
    CheckResult,
    Document,
    ExtractedField,
    Finding,
    KbChunk,
    OnboardingRequest,
    Supplier,
)


def _supplier_text(s: Supplier) -> str:
    return (
        f"{s.name} · registration {s.registration_number or '-'} · VAT {s.vat_number or '-'} · "
        f"{s.country or '-'} · {s.category.value if s.category else '-'} · {s.status.value}"
    )


def _documents(session: Session, request_id: uuid.UUID):
    docs = session.scalars(
        select(Document)
        .where(Document.request_id == request_id)
        .order_by(Document.created_at, Document.first_page)
    ).all()
    out = []
    for d in docs:
        fields = {
            f.name: f
            for f in session.scalars(
                select(ExtractedField).where(ExtractedField.document_id == d.id)
            )
        }
        out.append((d, session.get(Attachment, d.attachment_id).filename, fields))
    # stable order (files are processed in parallel threads), so the agent's prompt is the same
    # on every run and recorded responses can be replayed (T20)
    return sorted(out, key=lambda t: (t[1], t[0].first_page))


def _value(fields, name):
    f = fields.get(name)
    return f.normalised_value if f and f.normalised_value is not None else (f.value if f else None)


def case_summary(session: Session, request: OnboardingRequest, docs, matches) -> str:
    """What the agent is given (D-P6d): fields, check results, findings, code matches."""
    lines = [
        f"Supplier category: {request.supplier_category.value if request.supplier_category else 'unknown'}",
        "",
    ]
    for d, filename, fields in docs:
        lines.append(
            f"## {d.doc_type.value} ({filename} p.{d.first_page}-{d.last_page}, {d.status.value})"
        )
        for name, f in sorted(fields.items()):
            lines.append(f"- {name}: {f.value if f.value is not None else '(not found)'}")
        lines.append("")
    lines.append("## Automatic check results")
    checks = session.scalars(select(CheckResult).where(CheckResult.request_id == request.id)).all()
    for c in sorted(checks, key=lambda c: (c.check_name, c.detail or "")):
        lines.append(f"- {c.check_name}: {c.outcome.value} — {c.detail}")
    lines.append("\n## Findings already raised")
    findings = session.scalars(select(Finding).where(Finding.request_id == request.id)).all()
    for f in sorted(findings, key=lambda f: (f.risk_category.value, f.severity.value, f.message)):
        lines.append(f"- [{f.risk_category.value}, {f.severity.value}] {f.message}")
    lines.append("\n## Existing suppliers matched in code (exact registration / VAT / IBAN / name)")
    lines += [
        f"- supplier_id {m.supplier.id}: {m.supplier.name} — {', '.join(m.reasons)}"
        for m in sorted(matches, key=lambda m: m.supplier.name)
    ] or ["- none"]
    return "\n".join(lines)


def verify_request(
    session: Session,
    request_id: uuid.UUID,
    *,
    llm: LLM,
    embedder: Embedder,
    confidence_rules: ConfidenceRules,
    schemas: dict[DocType, DocumentSchema],
) -> None:
    request = session.get(OnboardingRequest, request_id)
    email_id = request.email_id
    docs = _documents(session, request_id)
    forms = [fields for d, _, fields in docs if d.doc_type is DocType.REGISTRATION_FORM]
    form = forms[0] if forms else {}
    ibans = [
        _value(fields, "iban")
        for d, _, fields in docs
        if d.doc_type in (DocType.REGISTRATION_FORM, DocType.BANK_LETTER) and _value(fields, "iban")
    ]
    suppliers = session.scalars(select(Supplier)).all()
    known = [
        KnownSupplier(
            str(s.id), s.name, s.registration_number, s.vat_number, s.iban, s.status.value
        )
        for s in suppliers
    ]
    by_id = {str(s.id): s for s in suppliers}

    # ── possible duplicates (D-P6b, code part) ──
    with step(session, email_id=email_id, request_id=request_id, name="duplicate_check") as detail:
        identity = RequestIdentity(
            _value(form, "company_name"), _value(form, "registration_number"),
            _value(form, "vat_number"), ibans,
        )  # fmt: skip
        matches = find_duplicates(identity, known)
        for m in matches:
            session.add(Finding(
                request_id=request_id, source=FindingSource.CHECK,
                risk_category=RiskCategory.DUPLICATE_SUPPLIER, severity=Severity.HIGH,
                message=f"Possible duplicate of existing supplier {m.supplier.name} "
                        f"(same {', '.join(m.reasons)}) (Policy §5)",
                citation_kind=CitationKind.SUPPLIER, citation_ref=m.supplier.id,
                citation_text=_supplier_text(by_id[m.supplier.id]),
            ))  # fmt: skip
        detail["matches"] = [f"{m.supplier.name}: {', '.join(m.reasons)}" for m in matches]

    # ── bank-detail change (D-P6c, code only) ──
    with step(
        session, email_id=email_id, request_id=request_id, name="bank_change_check"
    ) as detail:
        changes = find_bank_changes(matches, ibans)
        for c in changes:
            session.add(Finding(
                request_id=request_id, source=FindingSource.CHECK,
                risk_category=RiskCategory.FINANCIAL_FRAUD, severity=Severity.HIGH,
                message=f"Bank details differ from the record of {c.match.supplier.name}: "
                        f"IBAN on record {c.old_iban}, request {c.new_iban} — verify by phone with a "
                        "known contact (Policy §4.3)",
                citation_kind=CitationKind.SUPPLIER, citation_ref=c.match.supplier.id,
                citation_text=_supplier_text(by_id[c.match.supplier.id]),
            ))  # fmt: skip
        detail["changes"] = [
            f"{c.match.supplier.name}: {c.old_iban} → {c.new_iban}" for c in changes
        ]
        detail["note"] = "Compared in code; the agent never sees bank details (T72)"

    # ── verification agent (D-P6d–h) ──
    agent_failed = False
    with step(session, email_id=email_id, request_id=request_id, name="agent") as detail:
        try:
            run = run_agent(
                case_summary(session, request, docs, matches), llm, all_tools(),
                ToolContext(session, embedder),
            )  # fmt: skip
            policy_refs = set(
                session.scalars(select(KbChunk.ref).where(KbChunk.kind == KbKind.POLICY_SECTION))
            )
            files = set(
                session.scalars(
                    select(Attachment.filename).where(Attachment.request_id == request_id)
                )
            )
            checked = validate_findings(run.answer.findings, policy_refs, set(by_id), files)
            for f in checked.kept:
                if f.citation_kind is CitationKind.POLICY:
                    section = policy_section(session, f.citation_ref)
                    text = section.text if section else None
                elif f.citation_kind is CitationKind.SUPPLIER:
                    text = _supplier_text(by_id[f.citation_ref])
                else:
                    text = None
                session.add(Finding(
                    request_id=request_id, source=FindingSource.AGENT,
                    risk_category=f.risk_category, severity=f.severity, message=f.message,
                    citation_kind=f.citation_kind, citation_ref=f.citation_ref, citation_text=text,
                ))  # fmt: skip
            detail.update(
                turns=run.turns, tool_calls=run.tool_log, summary=run.answer.summary,
                kept=[f.message for f in checked.kept],
                dropped=[f"{f.message} — dropped: {why}" for f, why in checked.dropped],
            )  # fmt: skip
        except AgentFailed as e:
            agent_failed = True
            session.add(Finding(
                request_id=request_id, source=FindingSource.AGENT,
                risk_category=RiskCategory.DATA_QUALITY, severity=Severity.HIGH,
                message=f"Verification agent did not finish: {e}",
            ))  # fmt: skip
            detail["error"] = str(e)

    # ── confidence (D-P6a, P3) ──
    with step(session, email_id=email_id, request_id=request_id, name="confidence") as detail:
        docs = _documents(session, request_id)
        critical_conf, critical_missing, classification = [], [], []
        for d, filename, fields in docs:
            if d.status is not DocumentStatus.EXTRACTED:
                continue
            classification.append(
                (f"{filename} p.{d.first_page}", d.classification_confidence or 0.0)
            )
            for spec in schemas[d.doc_type].critical_fields:
                f = fields.get(spec.name)
                if f is None or f.value is None:
                    if spec.required:
                        critical_missing.append(f"{d.doc_type.value}.{spec.name}")
                elif f.confidence is not None:
                    critical_conf.append(f.confidence)
        checks = session.scalars(
            select(CheckResult).where(CheckResult.request_id == request_id)
        ).all()
        findings = session.scalars(select(Finding).where(Finding.request_id == request_id)).all()
        bad_files = session.scalars(
            select(Attachment.filename).where(
                Attachment.request_id == request_id,
                Attachment.status.in_([AttachmentStatus.FAILED, AttachmentStatus.UNSUPPORTED]),
            )
        ).all()
        result = score(Signals(
            critical_confidences=critical_conf, critical_missing=critical_missing,
            classification_confidences=classification, bad_files=list(bad_files),
            failed_checks=[c.check_name for c in checks if c.outcome is CheckOutcome.FAIL],
            skipped_checks=[c.check_name for c in checks if c.outcome is CheckOutcome.SKIPPED],
            finding_severities=[f.severity.value for f in findings], agent_failed=agent_failed,
        ), confidence_rules)  # fmt: skip
        request = session.get(OnboardingRequest, request_id)
        request.confidence_score = result.score
        request.confidence_level = result.level
        request.confidence_reasons = result.reasons
        detail.update(score=result.score, level=result.level.value, reasons=result.reasons)

    # ── routing (P4, D-P6i, R36) ──
    with step(session, email_id=email_id, request_id=request_id, name="routing") as detail:
        decision = route(RouteSignals(
            findings=[
                RouteFinding(
                    f.risk_category, f.severity.value, f.message,
                    bank_change=f.risk_category is RiskCategory.FINANCIAL_FRAUD
                    and f.citation_kind is CitationKind.SUPPLIER,
                )
                for f in findings
            ],
            failed_checks=[c.check_name for c in checks if c.outcome is CheckOutcome.FAIL],
            confidence=result.level,
        ))  # fmt: skip
        request = session.get(OnboardingRequest, request_id)
        request.status = decision.queue
        detail.update(queue=decision.queue.value, reasons=decision.reasons)


def summary_for(session: Session, request_id: uuid.UUID) -> str:
    """The Phase 6 case summary for a request, rebuilt from the database (used by the chat)."""
    request = session.get(OnboardingRequest, request_id)
    docs = _documents(session, request_id)
    form = next((f for d, _, f in docs if d.doc_type is DocType.REGISTRATION_FORM), {})
    ibans = [
        _value(f, "iban")
        for d, _, f in docs
        if d.doc_type in (DocType.REGISTRATION_FORM, DocType.BANK_LETTER) and _value(f, "iban")
    ]
    known = [
        KnownSupplier(
            str(s.id), s.name, s.registration_number, s.vat_number, s.iban, s.status.value
        )
        for s in session.scalars(select(Supplier))
    ]
    identity = RequestIdentity(
        _value(form, "company_name"), _value(form, "registration_number"),
        _value(form, "vat_number"), ibans,
    )  # fmt: skip
    return case_summary(session, request, docs, find_duplicates(identity, known))
