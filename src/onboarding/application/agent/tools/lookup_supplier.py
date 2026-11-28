"""Tool: search the existing supplier list (hybrid search, Phase 5). Results carry the supplier
record id as the citation and never contain bank details (P2, D-P5c)."""

import uuid

from pydantic import BaseModel, Field

from onboarding.application.agent.tools import Tool, ToolContext
from onboarding.application.queries import knowledge


class LookupSupplierInput(BaseModel):
    query: str = Field(description="Company name, registration number or VAT number to look for")
    k: int = Field(default=5, ge=1, le=10, description="How many suppliers to return")


def run(context: ToolContext, args: LookupSupplierInput) -> list[dict]:
    results = []
    for hit in knowledge.lookup_supplier(context.knowledge, context.embedder, args.query, args.k):
        s = context.uow.suppliers.get(uuid.UUID(hit.ref))
        if s is None:
            continue
        results.append({
            "supplier_id": str(s.id), "name": s.name,
            "registration_number": s.registration_number, "vat_number": s.vat_number,
            "country": s.country, "category": s.category.value if s.category else None,
            "status": s.status.value, "score": hit.score,
        })  # fmt: skip
    return results


TOOL = Tool(
    name="lookup_supplier",
    description=(
        "Search Kestrel's existing supplier list by name, registration number or VAT number. "
        "Returns supplier records (no bank details) with supplier_id; cite the supplier_id."
    ),
    input_model=LookupSupplierInput,
    run=run,
)
