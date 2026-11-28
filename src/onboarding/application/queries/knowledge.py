"""Hybrid search over the knowledge base (P5): vector and full-text candidates merged by
reciprocal rank (D-P5a). `search_policy` and `lookup_supplier` are what the agent's tools wrap.

Privacy (T72): the query is redacted before it goes to the embedding provider; the full-text side
runs locally on the original query.
"""

from onboarding.application.queries.dtos import SearchHit
from onboarding.application.queries.interfaces import KnowledgeSearch
from onboarding.domain.enums import KbKind
from onboarding.domain.interfaces.embedder import Embedder
from onboarding.domain.redaction import redact
from onboarding.domain.rules.verification.retrieval import query_terms, rrf_merge

CANDIDATES = 20  # per side, before the merge


def search(
    knowledge: KnowledgeSearch, embedder: Embedder, kind: KbKind, query: str, k: int = 5
) -> list[SearchHit]:
    """Hybrid search (D-P5a): vector and full-text candidates merged by reciprocal rank."""
    vector = embedder.embed_query(
        redact(query, {})
    )  # T72: the embedding provider never sees an IBAN
    by_vector = knowledge.nearest(kind, vector, CANDIDATES)
    by_text = knowledge.matching(kind, query_terms(query), CANDIDATES)
    merged = rrf_merge([by_vector, by_text])[:k]
    chunks = knowledge.chunks([i for i, _ in merged])
    return [
        SearchHit(chunks[i].ref, chunks[i].title, chunks[i].text, round(s, 5)) for i, s in merged
    ]


def search_policy(
    knowledge: KnowledgeSearch, embedder: Embedder, query: str, k: int = 3
) -> list[SearchHit]:
    return search(knowledge, embedder, KbKind.POLICY_SECTION, query, k)


def lookup_supplier(
    knowledge: KnowledgeSearch, embedder: Embedder, query: str, k: int = 5
) -> list[SearchHit]:
    return search(knowledge, embedder, KbKind.SUPPLIER, query, k)
