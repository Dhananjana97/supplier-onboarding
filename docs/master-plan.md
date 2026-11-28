# Supplier Onboarding Agent — Master Plan

**Purpose:** Flat Rock Technology "Agentic AI Engineer" test task (interview, not production).
**Deadline:** Sun 29 Nov 2026, 12:00 (+0530). Plan written Fri 27 Nov, 10:30 → ~49 h left.
**Status:** DRAFT — awaiting approval.

---

## 1. Goal

An email with supplier onboarding documents arrives → the system extracts structured data,
checks it against company policy and the existing supplier list (RAG), and puts the case into
a human sign-off queue with clear, cited reasons. Shown running live, end to end, in a short
screen recording with 3 different attachments.

## 2. Guiding principles

1. **AI only where it adds value.** Plain code for anything deterministic; a single LLM call
   where the task is fixed; an agent only where the next step depends on what was found.
2. **Every phase ends runnable and tested.** If time runs out, the last finished phase is the
   submission.
3. **A human gives the final approval for every supplier.** The system prepares, verifies and
   prioritises; its compliance decision carries a calculated confidence level — high confidence
   continues to Fast-track, low confidence is flagged for human feedback. It never approves or
   rejects on its own.
4. **Swappable providers.** LLM provider and model chosen by config, not code.
5. **Built from scratch.** No code, prompts or data from any employer project.

## 3. Decisions

Decisions are kept in two logs, each with its reasons:
- **Business:** [business-assumptions.md](business-assumptions.md)
- **Technical:** [technical-decisions.md](technical-decisions.md)

Planning decision: the screen recording is made at the end (or straight after MVP if it already
covers the assignment).

## 4. High-level architecture

```
 .eml ──► Drop folder ──► Gate ──► Request created ──► Pipeline (Celery + RabbitMQ) ───────┐
                                                 1. Parse files (code)                     │
                                                 2. Classify + extract (LLM, validate/retry)│
                                                 3. Deterministic checks (code)            │
                                                 4. Verification agent (RAG + tools)        │
                                                 5. Routing rules (code)                   │
                                                                                           ▼
   Postgres (cases, documents, fields, findings, suppliers, audit) + pgvector (policy, suppliers)
                                                                                           │
   Web UI (FastAPI/HTMX/SSE): Inbox · Live pipeline view · Case review + chat · Queues ◄───┘
   LangSmith: trace per case
```

## 5. Milestones

Each milestone gets its own plan, split into phases. Each phase: plan → build → test → demo → done.

### M1 — MVP (end-to-end, recordable)
Detailed plan: [m1-plan.md](m1-plan.md) (9 phases; Phase 8 "UI and usability" added 28 Nov). Indicative phases below:
1. **Foundations** — project skeleton, Docker Compose (app, Celery worker, RabbitMQ, Postgres/pgvector), config, LLM/embedding wrappers, LangSmith, sample data (policy, supplier list, documents).
2. **Intake and live UI skeleton** — `.eml` drop folder, gate, onboarding request + attachment storage, inbox page, live pipeline view over SSE.
3. **Parsing and extraction** — text PDF, XLSX, CSV, vision for PNG/JPG/scans; classification; schemas with value + confidence + source quote; normalisation; validate-and-retry; bad-file handling.
4. **Knowledge base and checks** — policy + supplier list in pgvector; deterministic checks (mandatory docs, IBAN, expiry, cross-document consistency).
5. **Verification agent and routing** — LangGraph agent with tools, cited findings, routing rules enforced in code, queues.
6. **Human review and chat** — case page with evidence, approve / correct / reject, decision log, case chat.
7. **UI and usability** — app shell and design system, queues dashboard, clearer inbox and live view, case page and review UX (after review and chat, so nothing is restyled twice).
8. **Accuracy and tests** — test set with known answers, per-field accuracy script, unit + pipeline tests.

**Exit:** 3 emails with different attachments run live in the UI, land in different queues with cited reasons, a reviewer signs one off, each case has a LangSmith trace.

### M1.1 — Scale-out basics
Celery + RabbitMQ are already in the MVP (T30, T31). M1.1 adds: separate `gate` and `extraction` queues with their own worker counts (T46); Message-ID dedupe (R5); burst test (R52).

### M2 — Hybrid OCR and reliable fan-out
- **Hybrid OCR:** local OCR alongside LLM vision for scans/images; compare critical values (IBAN, VAT, dates, amounts); disagreement → low confidence → needs attention. Measure vision-only vs OCR+LLM vs hybrid on the accuracy test set.
- **Per-file fan-out + join (T39):** replaces the MVP's one task per request (T43).
- **Transactional outbox (T41):** replaces the MVP's "send right after commit" (T44).

### M3 — Robustness and memory
- Feature-flagged **subprocess extraction**: timeout kills the subprocess and memory is reclaimed.
- **Large files**: stream to temp files, process page batches, never load whole file into memory; size limits.
- Retries with backoff, model fallback, "never lost" handling (failed cases → review).
- Stale-work recovery: restart work stuck after a worker crash (T42).
- After a reviewer correction, re-run checks, agent, confidence and routing (R41a).
- Mask IBANs / personal data in logs; per-case token and cost tracking.

### Final — Ship
README (architecture, decisions, trade-offs, limitations, roadmap), clean public GitHub repo, screen recording.

## 6. Parking lot (decide later)

- "Extend with one tool" demo (VIES VAT validation or another tool) — **required by the assignment before recording**.
- IMAP polling for a real mailbox, if time allows (intake code keeps "get raw email" separate from "process raw email", so this adds one fetcher).
- Drafted "missing information" email to supplier.
- Other file types (e.g. DOCX), ISO certificate, compliance questionnaire.
- **Sensitive data in images and scanned PDFs (R49b, TQ12):** M1 redacts only text content by regex (T71); bank details or personal data inside images/scans still reach LLM vision until this is built. Candidate home: M2 with hybrid OCR.
- **Other personal data in text (R49c):** M1 redacts IBANs only (T72); email addresses, phone numbers and names still reach the LLM. Names need more than regex (e.g. a local NER model).

## 7. Time budget (rough, to be checked at each milestone)

| Milestone | Target finish |
|---|---|
| M1 MVP | Fri 27 Nov, late night |
| M1.1 Celery | Sat 28 Nov, morning |
| M2 Hybrid OCR | Sat 28 Nov, afternoon |
| M3 Robustness | Sat 28 Nov, night |
| Ship (README + recording) | Sun 29 Nov, before 12:00 |

If a milestone overruns, later milestones are cut, not the Ship step.
