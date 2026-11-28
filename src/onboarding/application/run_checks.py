"""run_checks: the request's extracted values → the seven checks (D-P5f) → a check_result per
row and a finding with its policy citation for every failure (D-P5l); live-view step `checks`
(P6). Verification and routing follow (Phase 6)."""

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from onboarding.application.kb import policy_section
from onboarding.application.steps import step
from onboarding.domain.enums import CitationKind, DocumentStatus, FindingSource
from onboarding.domain.rules.intake.file_type import MIME
from onboarding.domain.rules.verification.checks import run_all
from onboarding.domain.rules.verification.checks.base import (
    CaseValues,
    DocValues,
    FieldValue,
    PolicyRules,
)
from onboarding.infrastructure.database.models import (
    Attachment,
    CheckResult,
    Document,
    ExtractedField,
    Finding,
    OnboardingRequest,
)

_TYPE_BY_MIME = {mime: t for t, mime in MIME.items()}


def case_values(session: Session, request_id: uuid.UUID, today: date) -> CaseValues:
    request = session.get(OnboardingRequest, request_id)
    docs = session.scalars(
        select(Document)
        .where(Document.request_id == request_id, Document.status == DocumentStatus.EXTRACTED)
        .order_by(Document.created_at, Document.first_page)
    ).all()
    values = []
    for d in docs:
        attachment = session.get(Attachment, d.attachment_id)
        pages = (
            f"p.{d.first_page}"
            if d.first_page == d.last_page
            else f"p.{d.first_page}-{d.last_page}"
        )
        fields = {
            f.name: FieldValue(f.value, f.normalised_value)
            for f in session.scalars(
                select(ExtractedField).where(ExtractedField.document_id == d.id)
            )
        }
        file_type = _TYPE_BY_MIME.get(attachment.content_type)
        values.append(
            DocValues(
                d.doc_type,
                f"{attachment.filename} {pages}",
                fields,
                file_type.value if file_type else None,
            )
        )
    return CaseValues(request.supplier_category, values, today)


def run_checks(
    session: Session, request_id: uuid.UUID, rules: PolicyRules, today: date | None = None
) -> list[CheckResult]:
    today = today or date.today()  # D-P5i: the day the check runs
    request = session.get(OnboardingRequest, request_id)
    with step(session, email_id=request.email_id, request_id=request_id, name="checks") as detail:
        rows = run_all(case_values(session, request_id, today), rules)
        saved = []
        for row in rows:
            result = CheckResult(
                request_id=request_id, check_name=row.check_name, outcome=row.outcome,
                detail=row.detail,
            )  # fmt: skip
            session.add(result)
            saved.append(result)
            if row.finding:
                section = policy_section(session, row.finding.policy_ref)
                session.add(Finding(
                    request_id=request_id, source=FindingSource.CHECK,
                    risk_category=row.finding.risk_category, severity=row.finding.severity,
                    message=row.finding.message, citation_kind=CitationKind.POLICY,
                    citation_ref=row.finding.policy_ref,
                    citation_text=section.text if section else None,
                ))  # fmt: skip
        detail["today"] = today.isoformat()
        detail["results"] = [f"{r.check_name}: {r.outcome.value}" for r in rows]
        detail["note"] = "Verification, confidence and routing follow"
    return saved
