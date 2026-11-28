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

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from onboarding.domain.enums import KbKind, SupplierCategory, SupplierStatus
from onboarding.domain.interfaces.embedder import Embedder
from onboarding.domain.redaction import contains_iban, redact
from onboarding.domain.rules.verification.policy import split_policy
from onboarding.domain.rules.verification.retrieval import query_terms, rrf_merge
from onboarding.infrastructure.database.models import KbChunk, KbSource, Supplier

CANDIDATES = 20  # per side, before the merge


class KbLoadBlocked(ValueError):
    """A chunk would have sent an IBAN to the embedding provider (P7)."""


@dataclass(frozen=True)
class Chunk:
    ref: str
    title: str
    text: str


@dataclass(frozen=True)
class SearchHit:
    ref: str
    title: str | None
    text: str
    score: float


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


def _replace(session: Session, kind: KbKind, chunks: list[Chunk], embedder: Embedder) -> str:
    """Re-embeds a kind of chunk unless its content hash is unchanged."""
    for c in chunks:
        if contains_iban(f"{c.title}\n{c.text}"):
            raise KbLoadBlocked(f"{kind.value} chunk {c.ref} contains an IBAN; load stopped")
    digest = _hash(chunks)
    source = session.get(KbSource, kind)
    if source is not None and source.sha256 == digest:
        return "unchanged"
    vectors = embedder.embed_documents([f"{c.title}\n{c.text}" for c in chunks])
    session.execute(delete(KbChunk).where(KbChunk.kind == kind))
    session.add_all(
        KbChunk(kind=kind, ref=c.ref, title=c.title, text=c.text, embedding=v)
        for c, v in zip(chunks, vectors, strict=True)
    )
    if source is None:
        session.add(KbSource(kind=kind, sha256=digest))
    else:
        source.sha256 = digest
        source.loaded_at = func.now()
    session.commit()
    return f"loaded {len(chunks)}"


SEED_NAMESPACE = uuid.UUID("6f1c2a4e-0b7d-4e7a-9c1e-5b3d2f8a9e10")


def seed_supplier_id(row: dict[str, str]) -> uuid.UUID:
    """Seeded suppliers get a stable id (from the registration number, else the name), so prompts
    that mention supplier ids are the same in every database — needed to replay recorded LLM
    responses (T20, D-P9e)."""
    return uuid.uuid5(SEED_NAMESPACE, row.get("registration_number") or row["name"])


def seed_suppliers(session: Session, rows: list[dict[str, str]]) -> str:
    """First load only: the CSV seeds an empty table; afterwards the DB is the source of truth."""
    if session.scalar(select(func.count()).select_from(Supplier)):
        return "kept (table not empty)"
    for r in rows:
        session.add(Supplier(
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
    session.commit()
    return f"seeded {len(rows)}"


def load_kb(
    session: Session, embedder: Embedder, policy_markdown: str, supplier_rows: list[dict[str, str]]
) -> dict[str, str]:
    summary = {"supplier_table": seed_suppliers(session, supplier_rows)}
    sections = split_policy(policy_markdown)
    summary["policy"] = _replace(
        session,
        KbKind.POLICY_SECTION,
        [Chunk(s.ref, s.title, s.text) for s in sections],
        embedder,
    )
    suppliers = session.scalars(select(Supplier).order_by(Supplier.name, Supplier.id)).all()
    summary["suppliers"] = _replace(
        session,
        KbKind.SUPPLIER,
        [Chunk(str(s.id), s.name, supplier_text(s)) for s in suppliers],
        embedder,
    )
    return summary


def search(
    session: Session, embedder: Embedder, kind: KbKind, query: str, k: int = 5
) -> list[SearchHit]:
    vector = embedder.embed_query(
        redact(query, {})
    )  # T72: the embedding provider never sees an IBAN
    by_vector = session.scalars(
        select(KbChunk.id)
        .where(KbChunk.kind == kind)
        .order_by(KbChunk.embedding.cosine_distance(vector))
        .limit(CANDIDATES)
    ).all()
    terms = query_terms(query)
    by_text: list[uuid.UUID] = []
    if terms:
        tsquery = func.to_tsquery("simple", " | ".join(terms))
        by_text = session.scalars(
            select(KbChunk.id)
            .where(KbChunk.kind == kind, KbChunk.search.op("@@")(tsquery))
            .order_by(func.ts_rank(KbChunk.search, tsquery).desc())
            .limit(CANDIDATES)
        ).all()
    merged = rrf_merge([by_vector, by_text])[:k]
    chunks = {
        c.id: c
        for c in session.scalars(select(KbChunk).where(KbChunk.id.in_([i for i, _ in merged])))
    }
    return [
        SearchHit(chunks[i].ref, chunks[i].title, chunks[i].text, round(s, 5)) for i, s in merged
    ]


def search_policy(session: Session, embedder: Embedder, query: str, k: int = 3) -> list[SearchHit]:
    return search(session, embedder, KbKind.POLICY_SECTION, query, k)


def lookup_supplier(
    session: Session, embedder: Embedder, query: str, k: int = 5
) -> list[SearchHit]:
    return search(session, embedder, KbKind.SUPPLIER, query, k)


def policy_section(session: Session, ref: str) -> KbChunk | None:
    return session.scalar(
        select(KbChunk).where(KbChunk.kind == KbKind.POLICY_SECTION, KbChunk.ref == ref)
    )
