"""process_email: decide whether an email is an onboarding request (D-P3d, D-P3e) and, if so,
create the request and start it (T38)."""

import uuid

from onboarding.application.steps import step
from onboarding.application.use_cases.create_request import create_request, start_request
from onboarding.domain.enums import EmailStatus, GateMethod
from onboarding.domain.interfaces.dispatcher import Dispatcher
from onboarding.domain.interfaces.llm import LLM
from onboarding.domain.interfaces.readers import EmlParser
from onboarding.domain.interfaces.storage import FileStorage
from onboarding.domain.interfaces.unit_of_work import UnitOfWork
from onboarding.domain.rules.intake.email import ParsedEmail
from onboarding.domain.rules.intake.gate import (
    GateAnswer,
    LlmGateDecision,
    email_status_for,
    keyword_hits,
)

BODY_LIMIT = 4000

GATE_SYSTEM = """You sort the inbox of a company's supplier-onboarding team.
An onboarding request is an email from a supplier (or would-be supplier) that asks to be
registered or sends registration documents (registration form, insurance certificate, bank
confirmation letter). Sales pitches, newsletters, invoices for existing work and other mail are
not onboarding requests. The email lists the onboarding keywords found in it: they are only a
hint, because the same words appear in other mail (event registration, staff onboarding).
Answer "unsure" only when a person really needs to look."""


def _gate_prompt(parsed: ParsedEmail, hits: list[str]) -> str:
    files = ", ".join(f"{a.filename} ({a.declared_type})" for a in parsed.attachments) or "none"
    found = ", ".join(repr(h) for h in hits) or "none"
    body = (parsed.body_text or "")[:BODY_LIMIT]
    return (
        f"From: {parsed.from_name} <{parsed.from_address}>\n"
        f"Subject: {parsed.subject or ''}\n"
        f"Attachments: {files}\n"
        f"Onboarding keywords found: {found}\n\n{body}"
    )


def decide(
    parsed: ParsedEmail, llm: LLM, keywords: list[str]
) -> tuple[GateAnswer, GateMethod, str]:
    hits = keyword_hits(parsed.subject, parsed.body_text, keywords)
    decision = llm.structured(
        "gate",
        [{"role": "user", "content": _gate_prompt(parsed, hits)}],
        LlmGateDecision,
        system=GATE_SYSTEM,
        max_tokens=1000,
    )
    return decision.decision, GateMethod.LLM, decision.reason


def process_email(
    email_id: uuid.UUID,
    *,
    uow: UnitOfWork,
    storage: FileStorage,
    llm: LLM,
    dispatcher: Dispatcher,
    keywords: list[str],
    parse_email: EmlParser,
    final_attempt: bool = True,
) -> EmailStatus | None:
    """Returns the new email status, or None if the email was already gated (redelivery).
    On a failure the error is re-raised so the worker can retry (T121). Only the final attempt
    marks the email FAILED; before that it stays RECEIVED so the retry gates it again."""
    with uow:
        email = uow.emails.get(email_id)
        if email is None or email.status is not EmailStatus.RECEIVED:
            return None
        parsed = parse_email(storage.read(email.raw_path))

        try:
            with step(uow, email_id=email_id, name="gate") as detail:
                answer, method, reason = decide(parsed, llm, keywords)
                detail.update(method=method.value, decision=answer.value, reason=reason)
                email = uow.emails.get(email_id)
                email.status = email_status_for(answer)
                email.status_reason = reason
                email.gate_method = method
                uow.emails.update(email)
        except Exception as e:
            if not final_attempt:
                raise
            email = uow.emails.get(email_id)
            email.status = EmailStatus.FAILED
            email.status_reason = f"Gate failed: {type(e).__name__}: {e}"
            uow.emails.update(email)
            uow.commit()
            raise

        if email.status is EmailStatus.ONBOARDING:
            request = create_request(uow, email, parsed, storage)
            uow.commit()
        else:
            request = None
    if request is not None:
        start_request(request.id, dispatcher)
    return email.status
