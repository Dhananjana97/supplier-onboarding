"""Status values must match the documented status model (architecture.md) and decisions."""

from onboarding.domain.enums import (
    AttachmentStatus,
    DecisionAction,
    EmailStatus,
    RequestStatus,
    RiskCategory,
    SupplierCategory,
)


def _values(enum) -> list[str]:
    return [e.value for e in enum]


def test_email_statuses():
    assert _values(EmailStatus) == [
        "received",
        "onboarding",
        "not_onboarding",
        "flagged",
        "failed",
    ]


def test_request_statuses_include_the_three_queues():
    assert {"fast_track", "needs_attention", "high_risk"} <= set(_values(RequestStatus))
    assert _values(RequestStatus)[:2] == ["pending", "processing"]
    assert {"approved", "rejected", "failed"} <= set(_values(RequestStatus))


def test_attachment_statuses():
    assert _values(AttachmentStatus) == [
        "stored",
        "extracting",
        "extracted",
        "unsupported",
        "failed",
    ]


def test_risk_categories_match_b18b():
    assert _values(RiskCategory) == [
        "compliance",
        "financial_fraud",
        "geopolitical",
        "duplicate_supplier",
        "data_quality",
    ]


def test_supplier_categories_match_b3():
    assert _values(SupplierCategory) == [
        "raw_materials",
        "logistics",
        "it_services",
        "on_site_contractors",
    ]


def test_officer_actions_cover_review_and_flagged_emails():
    assert set(_values(DecisionAction)) == {
        "approve",
        "reject",
        "correct",
        "mark_onboarding",
        "mark_not_onboarding",
    }


def test_enum_members_compare_equal_to_their_string():
    assert EmailStatus.FLAGGED == "flagged"
