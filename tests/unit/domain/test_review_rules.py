"""Officer review rules: approval, required notes, final states (B18, B20, D-P7c)."""

import pytest

from onboarding.domain.enums import DecisionAction, RequestStatus
from onboarding.domain.rules.review.review import can_act, can_approve, note_required

FT, NA, HR = RequestStatus.FAST_TRACK, RequestStatus.NEEDS_ATTENTION, RequestStatus.HIGH_RISK


@pytest.mark.parametrize(
    ("status", "mandatory_failed", "form_missing", "ok", "why"),
    [
        (FT, False, False, True, ""),
        (HR, False, False, True, ""),
        (NA, True, False, False, "mandatory document is missing"),
        (NA, False, True, False, "No registration form"),
        (RequestStatus.APPROVED, False, False, False, "final"),
        (RequestStatus.PROCESSING, False, False, False, "still processing"),
    ],
)
def test_approval_rule(status, mandatory_failed, form_missing, ok, why):
    verdict = can_approve(status, mandatory_failed, form_missing)
    assert verdict.ok is ok and why in verdict.reason


def test_note_rule():
    assert note_required(DecisionAction.REJECT, FT) and note_required(DecisionAction.CORRECT, NA)
    assert note_required(DecisionAction.APPROVE, HR)
    assert not note_required(DecisionAction.APPROVE, FT) and not note_required(
        DecisionAction.APPROVE, NA
    )


def test_final_states_refuse_any_action():
    assert not can_act(RequestStatus.REJECTED).ok and not can_act(RequestStatus.APPROVED).ok
