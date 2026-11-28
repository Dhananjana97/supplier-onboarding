"""What the verification agent may return, and which of its findings are kept (D-P6e): a finding
whose citation does not exist in the KB, the supplier table or the case is dropped."""

from dataclasses import dataclass

from pydantic import BaseModel, Field

from onboarding.domain.enums import CitationKind, RiskCategory, Severity


class AgentFinding(BaseModel):
    risk_category: RiskCategory
    severity: Severity
    message: str = Field(description="One or two sentences for the procurement officer")
    citation_kind: CitationKind = Field(description="policy, supplier or document")
    citation_ref: str = Field(
        description="Policy section like §4.2, a supplier_id from lookup_supplier, or a file name"
    )


class AgentAnswer(BaseModel):
    findings: list[AgentFinding] = Field(
        description="New issues only; empty when the case has nothing beyond the existing findings"
    )
    summary: str = Field(description="One short paragraph: what you checked and concluded")


@dataclass(frozen=True)
class Validated:
    kept: list[AgentFinding]
    dropped: list[tuple[AgentFinding, str]]


def validate_findings(
    findings: list[AgentFinding],
    policy_refs: set[str],
    supplier_ids: set[str],
    file_names: set[str],
) -> Validated:
    kept, dropped = [], []
    for f in findings:
        ref = f.citation_ref.strip()
        valid = {
            CitationKind.POLICY: ref in policy_refs,
            CitationKind.SUPPLIER: ref in supplier_ids,
            CitationKind.DOCUMENT: ref in file_names,
        }[f.citation_kind]
        if valid:
            kept.append(f.model_copy(update={"citation_ref": ref}))
        else:
            dropped.append((f, f"no valid citation ({f.citation_kind.value} '{ref}' not found)"))
    return Validated(kept, dropped)
