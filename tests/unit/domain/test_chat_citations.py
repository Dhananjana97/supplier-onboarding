"""Chat citations: valid markers kept and labelled, invalid ones removed and flagged (D-P7i)."""

from onboarding.domain.rules.review.chat_citations import check_citations

POLICY = {"§4.3": "Bank details", "§5": "Duplicate suppliers"}


SUPPLIERS = {"s-1": "Vandermolen Logistics B.V."}


def test_valid_citations_are_kept_and_labelled():
    a = check_citations(
        "Dup [[supplier:s-1]] per [[policy:§5]] in [[document:a.pdf]].",
        POLICY,
        SUPPLIERS,
        {"a.pdf"},
    )
    assert a.unverified is False
    assert [c["label"] for c in a.citations] == [
        "Vandermolen Logistics B.V.",
        "§5 Duplicate suppliers",
        "a.pdf",
    ]
    assert "[[supplier:s-1]]" in a.content


def test_invalid_citations_are_removed_and_flagged():
    a = check_citations("Rule [[policy:§12]] and [[supplier:nope]].", POLICY, SUPPLIERS, set())
    assert a.unverified is True and a.citations == [] and a.content == "Rule and."
