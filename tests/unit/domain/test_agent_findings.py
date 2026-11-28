"""Agent findings are kept only with a valid citation (D-P6e)."""

from onboarding.domain.enums import (
    CitationKind,
    RiskCategory,
    Severity,
)
from onboarding.domain.rules.verification.agent_findings import (
    AgentFinding,
    validate_findings,
)


def _finding(kind, ref, category=RiskCategory.COMPLIANCE):
    return AgentFinding(risk_category=category, severity=Severity.MEDIUM, message="m",
                        citation_kind=kind, citation_ref=ref)  # fmt: skip


def test_findings_without_a_valid_citation_are_dropped():
    findings = [
        _finding(CitationKind.POLICY, "§4.4"), _finding(CitationKind.POLICY, "§9"),
        _finding(CitationKind.SUPPLIER, "s-1"), _finding(CitationKind.SUPPLIER, "nope"),
        _finding(CitationKind.DOCUMENT, "a.pdf"), _finding(CitationKind.DOCUMENT, "b.pdf"),
    ]  # fmt: skip
    result = validate_findings(findings, {"§4.4"}, {"s-1"}, {"a.pdf"})
    assert [f.citation_ref for f in result.kept] == ["§4.4", "s-1", "a.pdf"]
    assert [why for _, why in result.dropped] == [
        "no valid citation (policy '§9' not found)",
        "no valid citation (supplier 'nope' not found)",
        "no valid citation (document 'b.pdf' not found)",
    ]
