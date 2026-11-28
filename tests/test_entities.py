"""Domain entities (refactor step 3, D-R1): defaults, and that each entity matches its table."""

import dataclasses
import uuid
from datetime import UTC, datetime

import pytest

from onboarding.domain import entities
from onboarding.domain.enums import AttachmentStatus, EmailStatus, RequestStatus, StepStatus
from onboarding.infrastructure.database import models

# Columns the database keeps for itself; entities don't carry them
DB_ONLY = {"updated_at", "search"}


@pytest.mark.parametrize("name", entities.__all__)
def test_entity_fields_match_the_table_columns(name):
    entity = getattr(entities, name)
    model = getattr(models, name)
    columns = {c.key for c in model.__table__.columns} - DB_ONLY
    fields = {f.name for f in dataclasses.fields(entity)}
    assert fields == columns


def test_ids_and_timestamps_are_set_on_creation():
    a = entities.Email(message_id="<a@x>", from_address="a@x", raw_path="emails/a.eml")
    b = entities.Email(message_id="<b@x>", from_address="b@x", raw_path="emails/b.eml")
    assert isinstance(a.id, uuid.UUID) and a.id != b.id
    assert a.created_at.tzinfo is UTC and a.created_at <= datetime.now(UTC)


def test_defaults_follow_the_data_model():
    email_id = uuid.uuid4()
    assert entities.Email(message_id="m", from_address="f", raw_path="r").status is (
        EmailStatus.RECEIVED
    )
    request = entities.OnboardingRequest(email_id=email_id)
    assert request.status is RequestStatus.PENDING and request.confidence_score is None
    attachment = entities.Attachment(
        request_id=request.id, filename="a.pdf", content_type="application/pdf",
        size_bytes=1, sha256="0" * 64, storage_path="k",
    )  # fmt: skip
    assert attachment.status is AttachmentStatus.STORED
    step = entities.PipelineStep(email_id=email_id, step="gate", status=StepStatus.STARTED)
    assert step.finished_at is None and step.detail is None
    assert entities.ChatMessage(request_id=request.id, role="user", content="q").unverified is False


def test_entities_are_keyword_only():
    with pytest.raises(TypeError):
        entities.Decision("approve", "Officer")  # type: ignore[misc]
