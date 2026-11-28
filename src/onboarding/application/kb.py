"""Knowledge base: load (policy sections + supplier records → pgvector; supplier table seeded
from the CSV once) and hybrid search — `search_policy`, `lookup_supplier` (P5), which the Phase 6
agent wraps as tools.

Privacy (T71/T72): supplier chunks carry no bank details (D-P5c); every chunk is checked with
`contains_iban` before embedding and the load stops on a hit (P7); search queries are redacted
before they go to the embedding provider (OpenAI, T91), while the full-text side runs locally
on the original query.
"""

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import date

from onboarding.application.queries.dtos import SearchHit
from onboarding.application.queries.interfaces import KnowledgeSearch
from onboarding.domain.entities import KbChunk, KbSource, Supplier
from onboarding.domain.enums import KbKind, SupplierCategory, SupplierStatus
from onboarding.domain.interfaces.embedder import Embedder
from onboarding.domain.interfaces.unit_of_work import UnitOfWork
from onboarding.domain.redaction import contains_iban, redact
from onboarding.domain.rules.verification.policy import split_policy
from onboarding.domain.rules.verification.retrieval import query_terms, rrf_merge

CANDIDATES = 20  # per side, before the merge


class KbLoadBlocked(ValueError):
    """A chunk would have sent an IBAN to the embedding provider (P7)."""


@dataclass(frozen=True)
class Chunk:
    ref: str
    title: str
    text: str


def supplier_text(s: Supplier) -> str:
    """What is embedded for a supplier — no IBAN or account holder (D-P5c)."""
    return "\n".join([
        s.name,
        f"Registration number: {s.registration_number or '-'}",
        f"VAT number: {s.vat_number or '-'}",
        f"Country: {s.country or '-'}",
        f"Category: {s.category.value if s.category else '-'}",
        f"Status: {s.status.value}",
    ])  # fmt: skip


def _hash(chunks: list[Chunk]) -> str:
    raw = json.dumps([[c.ref, c.title, c.text] for c in chunks], sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


def _replace(uow: UnitOfWork, kind: KbKind, chunks: list[Chunk], embedder: Embedder) -> str:
    """Re-embeds a kind of chunk unless its content hash is unchanged."""
    for c in chunks:
        if contains_iban(f"{c.title}\n{c.text}"):
            raise KbLoadBlocked(f"{kind.value} chunk {c.ref} contains an IBAN; load stopped")
    digest = _hash(chunks)
    source = uow.knowledge.source(kind)
    if source is not None and source.sha256 == digest:
        return "unchanged"
    vectors = embedder.embed_documents([f"{c.title}\n{c.text}" for c in chunks])
    uow.knowledge.replace_chunks(
        kind,
        [
            KbChunk(kind=kind, ref=c.ref, title=c.title, text=c.text, embedding=v)
            for c, v in zip(chunks, vectors, strict=True)
        ],
    )
    uow.knowledge.save_source(KbSource(kind=kind, sha256=digest))
    uow.commit()
    return f"loaded {len(chunks)}"


SEED_NAMESPACE = uuid.UUID("6f1c2a4e-0b7d-4e7a-9c1e-5b3d2f8a9e10")


def seed_supplier_id(row: dict[str, str]) -> uuid.UUID:
    """Seeded suppliers get a stable id (from the registration number, else the name), so prompts
    that mention supplier ids are the same in every database — needed to replay recorded LLM
    responses (T20, D-P9e)."""
    return uuid.uuid5(SEED_NAMESPACE, row.get("registration_number") or row["name"])


def seed_suppliers(uow: UnitOfWork, rows: list[dict[str, str]]) -> str:
    """First load only: the CSV seeds an empty table; afterwards the DB is the source of truth."""
    if uow.suppliers.count():
        return "kept (table not empty)"
    for r in rows:
        uow.suppliers.add(Supplier(
            id=seed_supplier_id(r),
            name=r["name"],
            registration_number=r.get("registration_number") or None,
            vat_number=r.get("vat_number") or None,
            country=r.get("country") or None,
            category=SupplierCategory(r["category"]) if r.get("category") else None,
            iban=r.get("iban") or None,
            account_holder=r.get("account_holder") or None,
            status=SupplierStatus(r.get("status") or "active"),
            onboarded_on=date.fromisoformat(r["onboarded_on"]) if r.get("onboarded_on") else None,
        ))  # fmt: skip
    uow.commit()
    return f"seeded {len(rows)}"


def load_kb(
    uow: UnitOfWork, embedder: Embedder, policy_markdown: str, supplier_rows: list[dict[str, str]]
) -> dict[str, str]:
    with uow:
        summary = {"supplier_table": seed_suppliers(uow, supplier_rows)}
        sections = split_policy(policy_markdown)
        summary["policy"] = _replace(
            uow,
            KbKind.POLICY_SECTION,
            [Chunk(s.ref, s.title, s.text) for s in sections],
            embedder,
        )
        summary["suppliers"] = _replace(
            uow,
            KbKind.SUPPLIER,
            [Chunk(str(s.id), s.name, supplier_text(s)) for s in uow.suppliers.all()],
            embedder,
        )
    return summary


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


def policy_section(uow: UnitOfWork, ref: str) -> KbChunk | None:
    """Inside an open unit of work."""
    return uow.knowledge.chunk(KbKind.POLICY_SECTION, ref)
