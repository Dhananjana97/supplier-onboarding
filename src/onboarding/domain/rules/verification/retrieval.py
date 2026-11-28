"""Hybrid retrieval merge (D-P5a2): reciprocal rank fusion, score = Σ 1 / (60 + rank)."""

import re
from collections.abc import Hashable, Sequence

RRF_K = 60


def rrf_merge[T: Hashable](
    rankings: Sequence[Sequence[T]], k: int = RRF_K
) -> list[tuple[T, float]]:
    """Each ranking is a list of ids, best first. Returns (id, score), best first."""
    scores: dict[T, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda kv: -kv[1])


def query_terms(query: str) -> list[str]:
    """Words for the `simple` full-text query, joined with OR for recall."""
    return list(dict.fromkeys(re.findall(r"[a-z0-9]+", query.lower())))
