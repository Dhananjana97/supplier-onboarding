"""Pipeline-step rows for the live view (T48, P1). Each step is committed as soon as it starts
and again when it ends, so the browser sees it happen."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from onboarding.domain.enums import StepStatus
from onboarding.infrastructure.database.models import PipelineStep


def record_step(
    session: Session,
    *,
    email_id: uuid.UUID,
    step: str,
    status: StepStatus = StepStatus.DONE,
    request_id: uuid.UUID | None = None,
    detail: dict[str, Any] | None = None,
) -> PipelineStep:
    """A step that is already finished (or failed) when it is written."""
    now = datetime.now(UTC)
    row = PipelineStep(
        email_id=email_id,
        request_id=request_id,
        step=step,
        status=status,
        detail=detail,
        started_at=now,
        finished_at=None if status is StepStatus.STARTED else now,
    )
    session.add(row)
    session.commit()
    return row


@contextmanager
def step(
    session: Session, *, email_id: uuid.UUID, name: str, request_id: uuid.UUID | None = None
) -> Iterator[dict[str, Any]]:
    """Writes `started`, yields a detail dict to fill, then writes `done` — or `failed` with the
    error if the block raises (the error is re-raised)."""
    row = record_step(
        session, email_id=email_id, step=name, status=StepStatus.STARTED, request_id=request_id
    )
    row_id = row.id
    detail: dict[str, Any] = {}
    try:
        yield detail
    except Exception as e:
        session.rollback()
        failed = session.get(PipelineStep, row_id)
        failed.status = StepStatus.FAILED
        failed.detail = {**detail, "error": f"{type(e).__name__}: {e}"}
        failed.finished_at = datetime.now(UTC)
        session.commit()
        raise
    row = session.get(PipelineStep, row_id)
    row.status = StepStatus.DONE
    row.detail = detail or None
    row.finished_at = datetime.now(UTC)
    session.commit()
