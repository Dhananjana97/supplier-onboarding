"""Turns processed cases in the database into accuracy results (fields, cases, timing)."""

from pathlib import Path

from onboarding.application.evaluation.accuracy import CaseResult, FieldResult, compare
from onboarding.application.evaluation.runner import CaseRun
from onboarding.domain.entities import Attachment
from onboarding.domain.enums import DocType, DocumentStatus
from onboarding.domain.interfaces.unit_of_work import UnitOfWork
from onboarding.domain.rules.extraction.document_schema import DocumentSchema


def file_format(uow: UnitOfWork, attachment: Attachment) -> str:
    suffix = Path(attachment.filename).suffix.lower()
    if suffix == ".pdf":
        image = any(p.image_path for p in uow.documents.pages(attachment.id))
        return "scanned_pdf" if image else "text_pdf"
    return {".png": "photo", ".jpg": "photo", ".jpeg": "photo", ".xlsx": "xlsx", ".csv": "csv"}.get(
        suffix, suffix.lstrip(".")
    )


def collect_case(
    uow: UnitOfWork,
    case_id: str,
    answer: dict,
    run: CaseRun,
    schemas: dict[DocType, DocumentSchema],
    llm_calls: int,
) -> tuple[list[FieldResult], CaseResult]:
    with uow:
        return _collect(uow, case_id, answer, run, schemas, llm_calls)


def _collect(uow, case_id, answer, run, schemas, llm_calls):
    email = uow.emails.get(run.email_id) if run.email_id else None
    request = uow.requests.get(run.request_id) if run.request_id else None
    case = CaseResult(
        case=case_id, expected_email_status=answer["email_status"],
        email_status=email.status.value if email else None, expected_queue=answer["queue"],
        queue=request.status.value if request else None,
        confidence=request.confidence_score if request else None, llm_calls=llm_calls,
    )  # fmt: skip
    fields: list[FieldResult] = []
    if request is None:
        return fields, case
    attachments = {a.filename: a for a in uow.requests.attachments(request.id)}
    extracted = uow.documents.documents(request.id, statuses=[DocumentStatus.EXTRACTED])
    for file_entry in answer["files"]:
        att = attachments.get(file_entry["file"])
        fmt = file_format(uow, att) if att else "missing"
        docs = (
            sorted((d for d in extracted if d.attachment_id == att.id), key=lambda d: d.first_page)
            if att else []
        )  # fmt: skip
        for exp_doc in file_entry["documents"]:
            doc_type = DocType(exp_doc["doc_type"])
            doc = next(
                (
                    d
                    for d in docs
                    if d.doc_type is doc_type and d.first_page == exp_doc["first_page"]
                ),
                None,
            )
            doc = doc or next((d for d in docs if d.doc_type is doc_type), None)
            got = {f.name: f for f in uow.documents.fields(doc.id)} if doc else {}
            for spec in schemas[doc_type].fields:
                expected = exp_doc["fields"].get(spec.name)
                f = got.get(spec.name)
                outcome = compare(
                    spec.type, expected, f.value if f else None, f.normalised_value if f else None
                )
                fields.append(FieldResult(
                    case=case_id, file=file_entry["file"], format=fmt, doc_type=doc_type.value, field=spec.name,
                    outcome=outcome, confidence=f.confidence if f else None, critical=spec.critical,
                    expected=expected.get("value") if expected else None,
                    got=(f.normalised_value if f and f.normalised_value is not None else (f.value if f else None)),
                ))  # fmt: skip
                if spec.critical and outcome != "correct":
                    case.critical_wrong.append(f"{doc_type.value}.{spec.name}")
    timed = [
        (s.step, (s.finished_at - s.started_at).total_seconds())
        for s in uow.steps.for_email(email.id)
        if s.finished_at and s.started_at
    ]
    if timed:
        case.slowest_step, case.slowest_seconds = max(timed, key=lambda t: t[1])
    return fields, case
