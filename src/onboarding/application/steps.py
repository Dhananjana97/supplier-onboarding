"""Pipeline-step rows for the live view (T48, P1). Each step is committed as soon as it starts
and again when it ends, so the browser sees it happen. Both helpers work inside an open unit of
work and commit it, so whatever the use case changed so far is committed with the step."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from onboarding.domain.entities import PipelineStep
from onboarding.domain.enums import StepStatus
from onboarding.domain.interfaces.unit_of_work import UnitOfWork


def record_step(
    uow: UnitOfWork,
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
    uow.steps.add(row)
    uow.commit()
    return row


def _finish(uow: UnitOfWork, step_id: uuid.UUID, status: StepStatus, detail) -> None:
    row = uow.steps.get(step_id)
    row.status = status
    row.detail = detail
    row.finished_at = datetime.now(UTC)
    uow.steps.update(row)
    uow.commit()


@contextmanager
def step(
    uow: UnitOfWork, *, email_id: uuid.UUID, name: str, request_id: uuid.UUID | None = None
) -> Iterator[dict[str, Any]]:
    """Writes `started`, yields a detail dict to fill, then writes `done` — or `failed` with the
    error if the block raises (the error is re-raised; the block's uncommitted work is dropped)."""
    row = record_step(
        uow, email_id=email_id, step=name, status=StepStatus.STARTED, request_id=request_id
    )
    detail: dict[str, Any] = {}
    try:
        yield detail
    except Exception as e:
        uow.rollback()
        _finish(uow, row.id, StepStatus.FAILED, {**detail, "error": f"{type(e).__name__}: {e}"})
        raise
    _finish(uow, row.id, StepStatus.DONE, detail or None)
