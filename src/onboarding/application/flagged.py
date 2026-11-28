"""The officer decides a flagged email (B32): onboarding → request created and started;
not onboarding → closed with the note. Each decision is logged (R42) with the configured
officer (D-P3i)."""

import uuid

from sqlalchemy.orm import Session

from onboarding.application.requests import create_request, start_request
from onboarding.application.steps import record_step
from onboarding.domain.enums import DecisionAction, EmailStatus, GateMethod
from onboarding.domain.interfaces.dispatcher import Dispatcher
from onboarding.domain.interfaces.storage import FileStorage
from onboarding.infrastructure.database.models import Decision, Email
from onboarding.infrastructure.eml_reader import parse_eml


class NotFlagged(ValueError):
    """Only flagged emails wait for the officer."""


def _flagged(session: Session, email_id: uuid.UUID) -> Email:
    email = session.get(Email, email_id)
    if email is None or email.status is not EmailStatus.FLAGGED:
        raise NotFlagged(f"email {email_id} is not waiting for an officer decision")
    return email


def mark_onboarding(
    session: Session,
    email_id: uuid.UUID,
    *,
    officer: str,
    note: str | None,
    storage: FileStorage,
    dispatcher: Dispatcher,
) -> uuid.UUID:
    email = _flagged(session, email_id)
    email.status = EmailStatus.ONBOARDING
    email.gate_method = GateMethod.OFFICER
    email.status_reason = f"Marked onboarding by {officer}" + (f": {note}" if note else "")
    session.add(
        Decision(
            email_id=email_id, action=DecisionAction.MARK_ONBOARDING, officer=officer, note=note
        )
    )
    record_step(
        session,
        email_id=email_id,
        step="officer_decision",
        detail={"decision": "onboarding", "officer": officer, "note": note},
    )
    request = create_request(session, email, parse_eml(storage.read(email.raw_path)), storage)
    session.commit()
    start_request(request.id, dispatcher)
    return request.id


def mark_not_onboarding(
    session: Session, email_id: uuid.UUID, *, officer: str, note: str | None
) -> None:
    email = _flagged(session, email_id)
    email.status = EmailStatus.NOT_ONBOARDING
    email.gate_method = GateMethod.OFFICER
    email.status_reason = f"Marked not onboarding by {officer}" + (f": {note}" if note else "")
    session.add(
        Decision(
            email_id=email_id, action=DecisionAction.MARK_NOT_ONBOARDING, officer=officer, note=note
        )
    )
    record_step(
        session,
        email_id=email_id,
        step="officer_decision",
        detail={"decision": "not_onboarding", "officer": officer, "note": note},
    )
