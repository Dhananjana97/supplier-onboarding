"""Intake: one .eml file → email row + raw file saved → file moved → process_email sent (T28, P4).

Saved on receipt (T29): the row is committed before the queue message is sent (T44).
A repeated Message-ID is skipped. An unreadable file still gets a row with status *failed*
and a reason, and goes to failed/ (D-P3g).
"""

import shutil
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from onboarding.application.steps import record_step
from onboarding.domain.enums import EmailStatus, StepStatus
from onboarding.domain.exceptions import EmlError
from onboarding.domain.interfaces.dispatcher import Dispatcher
from onboarding.domain.interfaces.storage import FileStorage
from onboarding.infrastructure.database.models import Email
from onboarding.infrastructure.eml_reader import fallback_message_id, parse_eml
from onboarding.infrastructure.storage import email_key


@dataclass(frozen=True)
class IntakeResult:
    outcome: Literal["saved", "duplicate", "failed"]
    email_id: uuid.UUID | None
    moved_to: Path


def _move(path: Path, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / path.name
    if target.exists():
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f")
        target = folder / f"{path.stem}.{stamp}{path.suffix}"
    shutil.move(str(path), target)
    return target


def _existing(session: Session, message_id: str) -> uuid.UUID | None:
    return session.scalar(select(Email.id).where(Email.message_id == message_id))


def intake_file(
    path: Path,
    *,
    session: Session,
    storage: FileStorage,
    dispatcher: Dispatcher,
    processed_dir: Path,
    failed_dir: Path,
) -> IntakeResult:
    raw = path.read_bytes()
    try:
        parsed = parse_eml(raw)
        error = None
    except EmlError as e:
        parsed, error = None, str(e)
    message_id = parsed.message_id if parsed else fallback_message_id(raw)

    if (existing := _existing(session, message_id)) is not None:
        return IntakeResult("duplicate", existing, _move(path, processed_dir))

    email_id = uuid.uuid4()
    storage.save(email_key(email_id), raw)
    email = Email(
        id=email_id,
        message_id=message_id,
        raw_path=email_key(email_id),
        from_address=parsed.from_address if parsed else "unknown",
        to_address=parsed.to_address if parsed else None,
        subject=parsed.subject if parsed else None,
        body_text=parsed.body_text if parsed else None,
        received_at=(parsed.received_at if parsed else None) or datetime.now(UTC),
        status=EmailStatus.RECEIVED if parsed else EmailStatus.FAILED,
        status_reason=None if parsed else f"Could not read the email: {error}",
    )
    session.add(email)
    try:
        session.flush()
    except IntegrityError:  # the same Message-ID arrived at the same moment
        session.rollback()
        return IntakeResult("duplicate", _existing(session, message_id), _move(path, processed_dir))

    detail = {"file": path.name}
    if parsed:
        detail |= {
            "attachments": [a.filename for a in parsed.attachments],
            "skipped_inline": parsed.skipped_inline,
        }
    else:
        detail["error"] = error
    record_step(
        session,
        email_id=email_id,
        step="received",
        status=StepStatus.DONE if parsed else StepStatus.FAILED,
        detail=detail,
    )  # commits the email row too

    if parsed is None:
        return IntakeResult("failed", email_id, _move(path, failed_dir))
    moved = _move(path, processed_dir)
    dispatcher.process_email(email_id)  # after the commit (T44)
    return IntakeResult("saved", email_id, moved)
