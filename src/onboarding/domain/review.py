"""Review rules (D-P7b, D-P7c, B18, B20, B34): when a request may be approved, and when the
officer must give a note. Approved and rejected are final (P2)."""

from dataclasses import dataclass

from onboarding.domain.enums import DecisionAction, RequestStatus

OPEN = {RequestStatus.FAST_TRACK, RequestStatus.NEEDS_ATTENTION, RequestStatus.HIGH_RISK}


@dataclass(frozen=True)
class Verdict:
    ok: bool
    reason: str = ""


def can_act(status: RequestStatus) -> Verdict:
    if status in OPEN:
        return Verdict(True)
    if status in (RequestStatus.APPROVED, RequestStatus.REJECTED):
        return Verdict(False, f"The request is already {status.value}; decisions are final (B20)")
    return Verdict(False, f"The request is still {status.value}; wait until it is routed")


def can_approve(
    status: RequestStatus, mandatory_documents_failed: bool, form_missing: bool
) -> Verdict:
    """D-P7b: from any open queue, except while a mandatory document or the registration form is
    missing — then the officer can only reject (B18, B22, B34)."""
    act = can_act(status)
    if not act.ok:
        return act
    if form_missing:
        return Verdict(
            False, "No registration form: the supplier can't be added (B34). Reject instead."
        )
    if mandatory_documents_failed:
        return Verdict(False, "A mandatory document is missing (Policy §3, B18). Reject instead.")
    return Verdict(True)


def note_required(action: DecisionAction, status: RequestStatus) -> bool:
    """D-P7c: reject, correct and approving a High-risk case need a note."""
    if action in (DecisionAction.REJECT, DecisionAction.CORRECT):
        return True
    return action is DecisionAction.APPROVE and status is RequestStatus.HIGH_RISK
