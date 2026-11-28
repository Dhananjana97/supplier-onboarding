"""Tool: search the Supplier Onboarding Policy (hybrid search, Phase 5). Results carry their
citation — the section ref (P2)."""

from pydantic import BaseModel, Field

from onboarding.application.agent.tools import Tool, ToolContext
from onboarding.application.queries import knowledge


class SearchPolicyInput(BaseModel):
    query: str = Field(description="What you want to know about the policy")
    k: int = Field(default=3, ge=1, le=6, description="How many sections to return")


def run(context: ToolContext, args: SearchPolicyInput) -> list[dict]:
    return [
        {"ref": h.ref, "title": h.title, "text": h.text, "score": h.score}
        for h in knowledge.search_policy(context.knowledge, context.embedder, args.query, args.k)
    ]


TOOL = Tool(
    name="search_policy",
    description=(
        "Search Kestrel's Supplier Onboarding Policy. Returns the best matching sections with "
        "their reference (e.g. §4.2), title and full text. Cite the ref in findings."
    ),
    input_model=SearchPolicyInput,
    run=run,
)
