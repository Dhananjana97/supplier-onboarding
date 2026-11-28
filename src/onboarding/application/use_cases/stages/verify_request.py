"""verify_request (Phase 6): possible duplicates → bank-detail change → verification agent →
confidence → routing. The request's status becomes its queue (R36: routing in code)."""

import uuid

from onboarding.application.agent.graph import AgentFailed, run_agent
from onboarding.application.agent.tools import ToolContext, all_tools
from onboarding.application.queries.interfaces import KnowledgeSearch
from onboarding.application.steps import step
from onboarding.application.use_cases.load_knowledge_base import policy_section
from onboarding.domain.entities import Finding, OnboardingRequest, Supplier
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
from onboarding.domain.interfaces.unit_of_work import UnitOfWork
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


def _supplier_text(s: Supplier) -> str:
    return (
        f"{s.name} · registration {s.registration_number or '-'} · VAT {s.vat_number or '-'} · "
        f"{s.country or '-'} · {s.category.value if s.category else '-'} · {s.status.value}"
    )


def _documents(uow: UnitOfWork, request_id: uuid.UUID):
    names = {a.id: a.filename for a in uow.requests.attachments(request_id)}
    out = []
    for d in uow.documents.documents(request_id):
        fields = {f.name: f for f in uow.documents.fields(d.id)}
        out.append((d, names[d.attachment_id], fields))
    # stable order (files are processed in parallel threads), so the agent's prompt is the same
    # on every run and recorded responses can be replayed (T20)
    return sorted(out, key=lambda t: (t[1], t[0].first_page))


def _value(fields, name):
    f = fields.get(name)
    return f.normalised_value if f and f.normalised_value is not None else (f.value if f else None)


def case_summary(uow: UnitOfWork, request: OnboardingRequest, docs, matches) -> str:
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
    checks = uow.verification.checks(request.id)
    for c in sorted(checks, key=lambda c: (c.check_name, c.detail or "")):
        lines.append(f"- {c.check_name}: {c.outcome.value} — {c.detail}")
    lines.append("\n## Findings already raised")
    findings = uow.verification.findings(request.id)
    for f in sorted(findings, key=lambda f: (f.risk_category.value, f.severity.value, f.message)):
        lines.append(f"- [{f.risk_category.value}, {f.severity.value}] {f.message}")
    lines.append("\n## Existing suppliers matched in code (exact registration / VAT / IBAN / name)")
    lines += [
        f"- supplier_id {m.supplier.id}: {m.supplier.name} — {', '.join(m.reasons)}"
        for m in sorted(matches, key=lambda m: m.supplier.name)
    ] or ["- none"]
    return "\n".join(lines)


def verify_request(
    uow: UnitOfWork,
    request_id: uuid.UUID,
    *,
    llm: LLM,
    embedder: Embedder,
    search: KnowledgeSearch,
    confidence_rules: ConfidenceRules,
    schemas: dict[DocType, DocumentSchema],
) -> None:
    """Runs inside the caller's open unit of work."""
    request = uow.requests.get(request_id)
    email_id = request.email_id
    docs = _documents(uow, request_id)
    forms = [fields for d, _, fields in docs if d.doc_type is DocType.REGISTRATION_FORM]
    form = forms[0] if forms else {}
    ibans = [
        _value(fields, "iban")
        for d, _, fields in docs
        if d.doc_type in (DocType.REGISTRATION_FORM, DocType.BANK_LETTER) and _value(fields, "iban")
    ]
    suppliers = uow.suppliers.all()
    known = [
        KnownSupplier(
            str(s.id), s.name, s.registration_number, s.vat_number, s.iban, s.status.value
        )
        for s in suppliers
    ]
    by_id = {str(s.id): s for s in suppliers}

    # ── possible duplicates (D-P6b, code part) ──
    with step(uow, email_id=email_id, request_id=request_id, name="duplicate_check") as detail:
        identity = RequestIdentity(
            _value(form, "company_name"), _value(form, "registration_number"),
            _value(form, "vat_number"), ibans,
        )  # fmt: skip
        matches = find_duplicates(identity, known)
        for m in matches:
            uow.verification.add_finding(Finding(
                request_id=request_id, source=FindingSource.CHECK,
                risk_category=RiskCategory.DUPLICATE_SUPPLIER, severity=Severity.HIGH,
                message=f"Possible duplicate of existing supplier {m.supplier.name} "
                        f"(same {', '.join(m.reasons)}) (Policy §5)",
                citation_kind=CitationKind.SUPPLIER, citation_ref=m.supplier.id,
                citation_text=_supplier_text(by_id[m.supplier.id]),
            ))  # fmt: skip
        detail["matches"] = [f"{m.supplier.name}: {', '.join(m.reasons)}" for m in matches]

    # ── bank-detail change (D-P6c, code only) ──
    with step(uow, email_id=email_id, request_id=request_id, name="bank_change_check") as detail:
        changes = find_bank_changes(matches, ibans)
        for c in changes:
            uow.verification.add_finding(Finding(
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
    with step(uow, email_id=email_id, request_id=request_id, name="agent") as detail:
        try:
            run = run_agent(
                case_summary(uow, request, docs, matches), llm, all_tools(),
                ToolContext(uow, embedder, search),
            )  # fmt: skip
            policy_refs = {c.ref for c in uow.knowledge.chunks(KbKind.POLICY_SECTION)}
            files = {a.filename for a in uow.requests.attachments(request_id)}
            checked = validate_findings(run.answer.findings, policy_refs, set(by_id), files)
            for f in checked.kept:
                if f.citation_kind is CitationKind.POLICY:
                    section = policy_section(uow, f.citation_ref)
                    text = section.text if section else None
                elif f.citation_kind is CitationKind.SUPPLIER:
                    text = _supplier_text(by_id[f.citation_ref])
                else:
                    text = None
                uow.verification.add_finding(Finding(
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
            uow.verification.add_finding(Finding(
                request_id=request_id, source=FindingSource.AGENT,
                risk_category=RiskCategory.DATA_QUALITY, severity=Severity.HIGH,
                message=f"Verification agent did not finish: {e}",
            ))  # fmt: skip
            detail["error"] = str(e)

    # ── confidence (D-P6a, P3) ──
    with step(uow, email_id=email_id, request_id=request_id, name="confidence") as detail:
        docs = _documents(uow, request_id)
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
        checks = uow.verification.checks(request_id)
        findings = uow.verification.findings(request_id)
        bad_files = [
            a.filename
            for a in uow.requests.attachments(
                request_id, statuses=[AttachmentStatus.FAILED, AttachmentStatus.UNSUPPORTED]
            )
        ]
        result = score(Signals(
            critical_confidences=critical_conf, critical_missing=critical_missing,
            classification_confidences=classification, bad_files=list(bad_files),
            failed_checks=[c.check_name for c in checks if c.outcome is CheckOutcome.FAIL],
            skipped_checks=[c.check_name for c in checks if c.outcome is CheckOutcome.SKIPPED],
            finding_severities=[f.severity.value for f in findings], agent_failed=agent_failed,
        ), confidence_rules)  # fmt: skip
        request = uow.requests.get(request_id)
        request.confidence_score = result.score
        request.confidence_level = result.level
        request.confidence_reasons = result.reasons
        uow.requests.update(request)
        detail.update(score=result.score, level=result.level.value, reasons=result.reasons)

    # ── routing (P4, D-P6i, R36) ──
    with step(uow, email_id=email_id, request_id=request_id, name="routing") as detail:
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
        request = uow.requests.get(request_id)
        request.status = decision.queue
        uow.requests.update(request)
        detail.update(queue=decision.queue.value, reasons=decision.reasons)


def summary_for(uow: UnitOfWork, request_id: uuid.UUID) -> str:
    """The Phase 6 case summary for a request, rebuilt from the database (used by the chat).
    Inside an open unit of work."""
    request = uow.requests.get(request_id)
    docs = _documents(uow, request_id)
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
        for s in uow.suppliers.all()
    ]
    identity = RequestIdentity(
        _value(form, "company_name"), _value(form, "registration_number"),
        _value(form, "vat_number"), ibans,
    )  # fmt: skip
    return case_summary(uow, request, docs, find_duplicates(identity, known))
