# Supplier Onboarding Agent — Master Plan

**Purpose:** Flat Rock Technology "Agentic AI Engineer" test task (interview, not production).
**Deadline:** Sun 29 Nov 2026, 12:00 (+0530). Plan written Fri 27 Nov, 10:30 → ~49 h left.
**Status:** DRAFT — awaiting approval.
**Current status (Sun 29 Nov):** **M1 MVP complete** — all 9 phases signed off, M1 exit
test passed live, pushed to GitHub with CI. **Done since M1** (see §5a): Gmail intake over IMAP,
clean-architecture refactor (merged to `main`, PRs #1 and #2), attachment downloads, pipeline
timeline and chat layout, README for Ship. **In progress, not committed:** gate change T120 (LLM
decides every email, keywords only a hint) and `--record-missing` replay mode with new recordings.
**Not built yet:** M1.1, M2, M3, the required "extend with one tool" demo (parking lot) and the
screen recording. Which of these come next, before the Sun 12:00 deadline, is an open decision
(see §7).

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

### M1 — MVP (end-to-end, recordable) ✅
**Status:** ✅ Complete — signed off Sat 28 Nov. Detailed plan and per-phase status: [m1-plan.md](m1-plan.md) (9 phases; Phase 8 "UI and usability" added 28 Nov, so accuracy became Phase 9). Indicative phases below (as first planned):
1. **Foundations** — project skeleton, Docker Compose (app, Celery worker, RabbitMQ, Postgres/pgvector), config, LLM/embedding wrappers, LangSmith, sample data (policy, supplier list, documents).
2. **Intake and live UI skeleton** — `.eml` drop folder, gate, onboarding request + attachment storage, inbox page, live pipeline view over SSE.
3. **Parsing and extraction** — text PDF, XLSX, CSV, vision for PNG/JPG/scans; classification; schemas with value + confidence + source quote; normalisation; validate-and-retry; bad-file handling.
4. **Knowledge base and checks** — policy + supplier list in pgvector; deterministic checks (mandatory docs, IBAN, expiry, cross-document consistency).
5. **Verification agent and routing** — LangGraph agent with tools, cited findings, routing rules enforced in code, queues.
6. **Human review and chat** — case page with evidence, approve / correct / reject, decision log, case chat.
7. **UI and usability** — app shell and design system, queues dashboard, clearer inbox and live view, case page and review UX (after review and chat, so nothing is restyled twice).
8. **Accuracy and tests** — test set with known answers, per-field accuracy script, unit + pipeline tests.

**Exit:** 3 emails with different attachments run live in the UI, land in different queues with cited reasons, a reviewer signs one off, each case has a LangSmith trace. **Passed Sat 28 Nov** (cases 1–3 → Fast-track, Needs attention, High risk; case 1 approved; traces present).

**Built beyond the first sketch:** per-field accuracy report (108/108 fields on the sample set, [accuracy-report.md](accuracy-report.md)); replay tests on recorded LLM responses (no API key); GitHub Actions CI; Message-ID dedupe in intake (listed under M1.1 below, already done). **Known open item:** the live test `test_review_chat_e2e` failed in the last full integration run, not yet diagnosed.

### 5a. Done after M1 (not in the first plan)
- **Gmail intake over IMAP** — built and pushed Sat 28 Nov (18700aa); live check passed, demo
  sign-off pending. Plan: [phases/gmail-imap-intake.md](phases/gmail-imap-intake.md). Covers the
  parking-lot item "IMAP polling for a real mailbox".
- **Clean-architecture refactor** (domain → application → infrastructure → presentation,
  repositories + unit of work, tests by layer with in-memory fakes) — steps 1–9 done Sat 28 Nov,
  merged to `main` (PR #1, d478a3a). Plan: [phases/refactor-clean-architecture.md](phases/refactor-clean-architecture.md).
- **UI additions** — attachment downloads (T119), pipeline timeline (stages across, events down),
  live chat searches and chat layout (8a0cdd5, d65d68f).
- **README for Ship** — architecture, how to run, Gmail setup, tests, accuracy, project layout
  (8045861, 3f45d16; merged in PR #2). Decisions, limitations, roadmap and tool how-to were
  drafted and then removed from the README (3f45d16).
- **In progress, not committed (29 Nov):** gate change T120 — the LLM decides every email,
  keywords are only a hint (code, tests, B39, T66 → superseded, architecture.md); replay tests
  gain `--record-missing` plus new recordings for the six sample cases.

### M1.1 — Scale-out basics — not started
Celery + RabbitMQ are already in the MVP (T30, T31). M1.1 adds: separate `gate` and `extraction` queues with their own worker counts (T46); Message-ID dedupe (R5) — **already built in M1** (intake skips a known Message-ID); burst test (R52).

### M2 — Hybrid OCR and reliable fan-out — not started
- **Hybrid OCR:** local OCR alongside LLM vision for scans/images; compare critical values (IBAN, VAT, dates, amounts); disagreement → low confidence → needs attention. Measure vision-only vs OCR+LLM vs hybrid on the accuracy test set.
- **Per-file fan-out + join (T39):** replaces the MVP's one task per request (T43).
- **Transactional outbox (T41):** replaces the MVP's "send right after commit" (T44).

### M3 — Robustness and memory — not started
- Feature-flagged **subprocess extraction**: timeout kills the subprocess and memory is reclaimed.
- **Large files**: stream to temp files, process page batches, never load whole file into memory; size limits.
- Retries with backoff, model fallback, "never lost" handling (failed cases → review).
- Stale-work recovery: restart work stuck after a worker crash (T42).
- After a reviewer correction, re-run checks, agent, confidence and routing (R41a).
- Mask IBANs / personal data in logs; per-case token and cost tracking.

### Final — Ship — partly done
README (architecture, decisions, trade-offs, limitations, roadmap), clean public GitHub repo, screen recording.
**Status 29 Nov:** README written (architecture, how to run, tests, accuracy, layout; decisions /
limitations / roadmap sections removed again in 3f45d16); repo on GitHub with CI. **Not done:**
screen recording.

## 6. Parking lot (decide later)

- "Extend with one tool" demo (VIES VAT validation or another tool) — **required by the assignment before recording**. **Not built yet** (status 28 Nov).
- ~~IMAP polling for a real mailbox~~ — **done Sat 28 Nov** (Gmail over IMAP, see §5a).
- Drafted "missing information" email to supplier.
- Other file types (e.g. DOCX), ISO certificate, compliance questionnaire.
- **Sensitive data in images and scanned PDFs (R49b, TQ12):** M1 redacts only text content by regex (T71); bank details or personal data inside images/scans still reach LLM vision until this is built. Candidate home: M2 with hybrid OCR.
- **Other personal data in text (R49c):** M1 redacts IBANs only (T72); email addresses, phone numbers and names still reach the LLM. Names need more than regex (e.g. a local NER model).

## 7. Time budget (rough, to be checked at each milestone)

| Milestone | Target finish | Actual (29 Nov) |
|---|---|---|
| M1 MVP | Fri 27 Nov, late night | ✅ Done Sat 28 Nov |
| Gmail intake (unplanned) | — | ✅ Done Sat 28 Nov |
| Clean-architecture refactor (unplanned) | — | ✅ Done and merged Sat 28 Nov |
| M1.1 Celery | Sat 28 Nov, morning | Not started (Message-ID dedupe already in M1) |
| M2 Hybrid OCR | Sat 28 Nov, afternoon | Not started |
| M3 Robustness | Sat 28 Nov, night | Not started |
| Tool demo (required) | before recording | Not started |
| Ship (README + recording) | Sun 29 Nov, before 12:00 | README done; recording not started |

M1 overran its target by about a day. **Open decision:** which of the tool demo, M1.1, M2 and M3
fit before Ship; the rule below says later milestones are cut, not Ship.

If a milestone overruns, later milestones are cut, not the Ship step.
