"""Onboarding requests: creation with attachment rows, the single way in (`start_request`, T38)
and the atomic claim. Processing itself is in process_request.py (Phase 4)."""

import hashlib
import uuid

from onboarding.application.steps import record_step, step
from onboarding.domain.entities import Attachment, Email, OnboardingRequest
from onboarding.domain.interfaces.dispatcher import Dispatcher
from onboarding.domain.interfaces.storage import FileStorage
from onboarding.domain.interfaces.unit_of_work import UnitOfWork
from onboarding.domain.rules.intake.email import ParsedEmail
from onboarding.domain.rules.intake.file_type import MIME, detect_type
from onboarding.domain.rules.intake.storage_keys import attachment_key


def create_request(
    uow: UnitOfWork, email: Email, parsed: ParsedEmail, storage: FileStorage
) -> OnboardingRequest:
    """One request per onboarding email (B6), with a row per kept attachment (committed).
    Runs inside the caller's open unit of work."""
    request = OnboardingRequest(email_id=email.id)
    uow.requests.add(request)
    record_step(uow, email_id=email.id, request_id=request.id, step="request_created")

    with step(uow, email_id=email.id, request_id=request.id, name="attachments_stored") as detail:
        files = []
        for att in parsed.attachments:
            attachment_id = uuid.uuid4()
            file_type = detect_type(att.data, att.filename)
            key = storage.save(attachment_key(request.id, attachment_id, att.filename), att.data)
            uow.requests.add_attachment(
                Attachment(
                    id=attachment_id,
                    request_id=request.id,
                    filename=att.filename,
                    content_type=MIME[file_type],
                    size_bytes=len(att.data),
                    sha256=hashlib.sha256(att.data).hexdigest(),
                    storage_path=key,
                )
            )
            files.append({"file": att.filename, "type": file_type.value, "size": len(att.data)})
        detail["files"] = files
        detail["skipped_inline"] = parsed.skipped_inline
        if not files:
            detail["note"] = "No attachments; a finding is added when the request is assembled"
    return request


def start_request(request_id: uuid.UUID, dispatcher: Dispatcher) -> None:
    """The only way a request enters processing (T38). Call after the request is committed."""
    dispatcher.process_request(request_id)


def claim_request(uow: UnitOfWork, request_id: uuid.UUID) -> bool:
    """pending → processing in one atomic update; False if another worker already has it.
    Runs inside the caller's open unit of work and commits it."""
    claimed = uow.requests.claim(request_id)
    uow.commit()
    return claimed
