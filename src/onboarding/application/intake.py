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

from onboarding.application.steps import record_step
from onboarding.domain.entities import Email
from onboarding.domain.enums import EmailStatus, StepStatus
from onboarding.domain.exceptions import DuplicateEmail, EmlError
from onboarding.domain.interfaces.dispatcher import Dispatcher
from onboarding.domain.interfaces.readers import EmlParser
from onboarding.domain.interfaces.storage import FileStorage
from onboarding.domain.interfaces.unit_of_work import UnitOfWork
from onboarding.domain.rules.intake.email import fallback_message_id
from onboarding.domain.rules.intake.storage_keys import email_key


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


def intake_file(
    path: Path,
    *,
    uow: UnitOfWork,
    storage: FileStorage,
    dispatcher: Dispatcher,
    parse_email: EmlParser,
    processed_dir: Path,
    failed_dir: Path,
) -> IntakeResult:
    raw = path.read_bytes()
    try:
        parsed = parse_email(raw)
        error = None
    except EmlError as e:
        parsed, error = None, str(e)
    message_id = parsed.message_id if parsed else fallback_message_id(raw)

    with uow:
        if (existing := uow.emails.id_by_message_id(message_id)) is not None:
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
        try:
            uow.emails.add(email)
        except DuplicateEmail:  # the same Message-ID arrived at the same moment
            existing = uow.emails.id_by_message_id(message_id)
            return IntakeResult("duplicate", existing, _move(path, processed_dir))

        detail = {"file": path.name}
        if parsed:
            detail |= {
                "attachments": [a.filename for a in parsed.attachments],
                "skipped_inline": parsed.skipped_inline,
            }
        else:
            detail["error"] = error
        record_step(
            uow,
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
