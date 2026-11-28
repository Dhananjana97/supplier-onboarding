"""Shared base for the read-model queries: each method opens its own short session."""

from collections.abc import Callable

from sqlalchemy.orm import Session


class SqlQueries:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory


def step_row(s) -> dict:
    return {
        "id": str(s.id),
        "step": s.step,
        "status": s.status.value,
        "detail": s.detail or {},
        "started_at": s.started_at,
        "finished_at": s.finished_at,
    }


def decision_row(d) -> dict:
    return {"action": d.action.value, "officer": d.officer, "note": d.note, "at": d.created_at}
