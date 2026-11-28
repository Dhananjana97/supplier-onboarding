"""The officer decides a flagged email (B32): onboarding → request created and started;
not onboarding → closed with the note. Each decision is logged (R42) with the configured
officer (D-P3i)."""

import uuid

from onboarding.application.steps import record_step
from onboarding.application.use_cases.create_request import create_request, start_request
from onboarding.domain.entities import Decision, Email
from onboarding.domain.enums import DecisionAction, EmailStatus, GateMethod
from onboarding.domain.interfaces.dispatcher import Dispatcher
from onboarding.domain.interfaces.readers import EmlParser
from onboarding.domain.interfaces.storage import FileStorage
from onboarding.domain.interfaces.unit_of_work import UnitOfWork


class NotFlagged(ValueError):
    """Only flagged emails wait for the officer."""


def _flagged(uow: UnitOfWork, email_id: uuid.UUID) -> Email:
    email = uow.emails.get(email_id)
    if email is None or email.status is not EmailStatus.FLAGGED:
        raise NotFlagged(f"email {email_id} is not waiting for an officer decision")
    return email


def mark_onboarding(
    uow: UnitOfWork,
    email_id: uuid.UUID,
    *,
    officer: str,
    note: str | None,
    storage: FileStorage,
    dispatcher: Dispatcher,
    parse_email: EmlParser,
) -> uuid.UUID:
    with uow:
        email = _flagged(uow, email_id)
        email.status = EmailStatus.ONBOARDING
        email.gate_method = GateMethod.OFFICER
        email.status_reason = f"Marked onboarding by {officer}" + (f": {note}" if note else "")
        uow.emails.update(email)
        uow.decisions.add(
            Decision(
                email_id=email_id, action=DecisionAction.MARK_ONBOARDING, officer=officer, note=note
            )
        )
        record_step(
            uow,
            email_id=email_id,
            step="officer_decision",
            detail={"decision": "onboarding", "officer": officer, "note": note},
        )
        request = create_request(uow, email, parse_email(storage.read(email.raw_path)), storage)
        uow.commit()
    start_request(request.id, dispatcher)
    return request.id


def mark_not_onboarding(
    uow: UnitOfWork, email_id: uuid.UUID, *, officer: str, note: str | None
) -> None:
    with uow:
        email = _flagged(uow, email_id)
        email.status = EmailStatus.NOT_ONBOARDING
        email.gate_method = GateMethod.OFFICER
        email.status_reason = f"Marked not onboarding by {officer}" + (f": {note}" if note else "")
        uow.emails.update(email)
        uow.decisions.add(
            Decision(
                email_id=email_id,
                action=DecisionAction.MARK_NOT_ONBOARDING,
                officer=officer,
                note=note,
            )
        )
        record_step(
            uow,
            email_id=email_id,
            step="officer_decision",
            detail={"decision": "not_onboarding", "officer": officer, "note": note},
        )
