"""Onboarding requests: creation with attachment rows, the single way in (`start_request`, T38),
and the Phase 3 stub of `process_request` (T43)."""

import hashlib
import uuid

from sqlalchemy import update
from sqlalchemy.orm import Session

from onboarding.application.ports import Dispatcher
from onboarding.application.steps import record_step, step
from onboarding.domain.email import ParsedEmail
from onboarding.domain.enums import RequestStatus
from onboarding.domain.file_type import MIME, detect_type
from onboarding.infrastructure.models import Attachment, Email, OnboardingRequest
from onboarding.infrastructure.storage import FileStorage, attachment_key


def create_request(
    session: Session, email: Email, parsed: ParsedEmail, storage: FileStorage
) -> OnboardingRequest:
    """One request per onboarding email (B6), with a row per kept attachment (committed)."""
    request = OnboardingRequest(id=uuid.uuid4(), email_id=email.id)
    session.add(request)
    session.flush()
    record_step(session, email_id=email.id, request_id=request.id, step="request_created")

    with step(
        session, email_id=email.id, request_id=request.id, name="attachments_stored"
    ) as detail:
        files = []
        for att in parsed.attachments:
            attachment_id = uuid.uuid4()
            file_type = detect_type(att.data, att.filename)
            key = storage.save(attachment_key(request.id, attachment_id, att.filename), att.data)
            session.add(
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


def claim_request(session: Session, request_id: uuid.UUID) -> bool:
    """pending → processing in one atomic update; False if another worker already has it."""
    result = session.execute(
        update(OnboardingRequest)
        .where(OnboardingRequest.id == request_id)
        .where(OnboardingRequest.status == RequestStatus.PENDING)
        .values(status=RequestStatus.PROCESSING)
    )
    session.commit()
    return result.rowcount == 1


def process_request(session: Session, request_id: uuid.UUID) -> bool:
    """Phase 3 stub: claims the request and records the step. Reading, classification and
    extraction come in Phase 4. Returns False when the request was already claimed."""
    if not claim_request(session, request_id):
        return False
    request = session.get(OnboardingRequest, request_id)
    with step(
        session, email_id=request.email_id, request_id=request_id, name="process_request"
    ) as detail:
        detail["note"] = "Stub — reading, classification and extraction come in Phase 4"
    return True
