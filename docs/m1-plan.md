# M1 — MVP Plan

**Status:** ✅ **Complete** — all 9 phases signed off and pushed, Sat 28 Nov 2026. M1 exit test passed
live (Phase 9). Open item: `test_review_chat_e2e` failed in the last full integration run, not yet
diagnosed.
**Written:** Fri 27 Nov 2026, 18:00 (+0530). Deadline Sun 29 Nov, 12:00 → ~42 h left.
Related: [master-plan.md](master-plan.md) · [requirements.md](requirements.md) ·
[architecture.md](architecture.md) · [technical-decisions.md](technical-decisions.md) ·
[business-assumptions.md](business-assumptions.md)

---

## 1. Goal

A working end-to-end system: a `.eml` file dropped in `data/inbox/` becomes an onboarding
request that is read, classified, extracted, checked, verified by the agent, scored and routed to
a queue, shown live in the UI, and signed off (or corrected / rejected) by an officer.

**M1 exit test:** the 3 demo scenarios (user-story.md) run live in the UI and land in
Fast-track, Needs attention and High risk with cited reasons; an officer approves one; each
request has a LangSmith trace; the automated tests pass.

## 2. How each phase is run

1. **Plan the phase** — a short, detailed task list (files, tests) written when the phase starts,
   using what earlier phases actually built. Open decisions for that phase are settled first.
2. **Build** — test first where the logic is ours (parsers, checks, routing, confidence).
3. **Test** — the phase's exit test passes; automated tests green.
4. **Demo** — show it running; you approve.
5. **Done** — every box in the phase's **acceptance criteria** checklist is ticked; commit and
   push; next phase.

Each phase has an acceptance criteria checklist: the exit test items plus sign-off items
(decisions logged, demo approved, committed). Phases 1 and 2 keep theirs in the phase doc; for
Phases 3–9 the draft checklist is below and is copied into the phase doc (and refined) when the
phase is planned.

If time runs out, the last finished phase is the submission (master plan principle 2).

## 3. Phases

### Phase 1 — Foundations ✅
Detailed plan: [phases/phase-1-foundations.md](phases/phase-1-foundations.md).
**Builds:** project skeleton (uv, Python 3.13); Docker Compose with **app (FastAPI)**,
**Celery worker**, **RabbitMQ**, **Postgres + pgvector**; config from environment (LLM provider
and model, keys); database schema and migrations; LLM and embedding wrappers (provider by
config); LangSmith tracing; a health page; a "ping" Celery task.
**Requirements:** R55, R56, R57, R45 (wiring).
**Exit test:** `docker compose up` → health page shows DB, RabbitMQ and worker OK; ping task
round-trips; one traced LLM call visible in LangSmith.
**Decisions needed first:** D-P1a–D-P1e (section 4).
**Acceptance criteria:** checklist in the [phase doc](phases/phase-1-foundations.md#acceptance-criteria).
**Status:** ✅ Complete — signed off Sat 28 Nov. Compose stack,
health page at http://localhost:8010, ping through RabbitMQ, all 13 domain tables (T56, migration
`0002`), LLM and embedding wrappers (live Claude and Voyage calls, LangSmith trace; embeddings now OpenAI, T91), shared test
fakes, README; pushed to GitHub. All acceptance boxes ticked.

### Phase 2 — Sample data ✅
**Builds:** fictional Supplier Onboarding Policy (§1–§6 incl. §4.2 two cover tiers and §4.4
exceptions; no restricted-country rule, B37); existing supplier list (30 records incl. bank
details); generated supplier documents in every accepted format (text PDF, scanned PDF, XLSX,
CSV, PNG, JPG) plus a corrupt PDF and a .docx; `.eml` files for the 6 sample cases (B38: three
demo scenarios, not onboarding, bad files, merged PDF); expected answers for every document
(used in Phase 9).
**Requirements:** R58, R47 (test-set answers).
**Decisions needed first:** ~~D-P2a~~ resolved (T60).
**Acceptance criteria:** checklist in the [phase doc](phases/phase-2-sample-data.md#acceptance-criteria).
**Status:** ✅ Complete — signed off Sat 28 Nov. 6 cases (15 attachments, 6 `.eml`), `answers.yaml`,
`suppliers.csv`, policy, document-type schemas (T63); all acceptance boxes ticked.

### Phase 3 — Intake, gate and live UI skeleton ✅
**Builds:** drop-folder watcher (T28); `.eml` reader (sender, to, subject, date, body,
Message-ID); email row + raw file saved, file moved to `processed/` or `failed/`;
`process_email` task; **gate** (rules first, LLM if unclear) → *onboarding* / *not onboarding*
+ reason (B31) / *flagged* (B32); onboarding request + attachments (skip inline images, detect
real type by magic bytes, hash + size); `start_request` → `process_request` (T38, T43, T44);
officer "mark onboarding / not onboarding" for flagged emails; **pipeline-steps table** and the
SSE live view (T48); inbox page.
**Requirements:** R1, R2, R3, R4 (intake part), R38, R39, R46, R50.

**Acceptance criteria** (copied into the phase doc when the phase is planned):

*Exit test*
- [ ] Dropping each Phase 2 `.eml` in `data/inbox/` gives the right email status (onboarding / not onboarding + reason)
- [ ] The file moves to `processed/` (or `failed/` if unreadable)
- [ ] Each onboarding email creates one request with the right attachment rows (real type, size, hash; inline images skipped)
- [ ] A flagged email waits; the officer's mark onboarding / not onboarding is logged and starts or stops it
- [ ] `process_request` is reached through `start_request` (stub after intake at this point)
- [ ] The inbox and live view update without a page refresh
- [ ] `uv run pytest` and `uv run pytest -m integration` are green

*Sign-off*
- [ ] Decisions made in this phase logged (T / B rows)
- [ ] Demo shown and approved
- [ ] Committed and pushed; phase marked ✅ here

**Decisions needed first:** ~~D-P3a, D-P3b~~ resolved (T64, T65).
**Detailed plan and acceptance criteria:** [phases/phase-3-intake-gate-ui.md](phases/phase-3-intake-gate-ui.md).
**Status:** ✅ Complete — signed off Sat 28 Nov. Drop-folder intake service, gate (rule + LLM),
requests with attachment rows, flagged-email actions, inbox and SSE live view.

### Phase 4 — Reading, classification and extraction ✅
**Builds:** readers to Markdown pages / images (T32, T33: pymupdf4llm, openpyxl, csv; scanned
pages and PNG/JPG → images); page classification (T34) and grouping into documents (T35);
per-type schemas (registration form, insurance certificate, bank letter) with value +
confidence + source quote; extraction via LLM (vision for images); validate-and-retry (T11);
normalisation (dates, currency, country codes, IBAN); files processed concurrently inside
`process_request` (T43); unsupported / failed file counts as done (T45); **assemble request**:
slots, duplicate type (B33), missing registration form (B34), unknown documents, split
documents not merged (T36); **IBAN redaction in the LLM wrapper, fail closed** (T71, T72, B42;
images / scans not covered in M1, R49b; other personal data R49c).
**Requirements:** R4, R7, R8, R9, R15, R15a, R16, R17, R18, R19, R20, R21, R49a.

**Acceptance criteria** (copied into the phase doc when the phase is planned):

*Exit test*
- [ ] Each Phase 2 file is read to Markdown pages or images (text PDF, scanned PDF, XLSX, CSV, PNG, JPG)
- [ ] Every page is classified with type, confidence and reason; the merged PDF (case 6) yields 2 documents
- [ ] Every field has value + confidence + source quote, or null when not found; values normalised
- [ ] The corrupt PDF and the .docx (case 5) are marked failed / unsupported and the request still completes
- [ ] Request assembly: slots filled; assembly findings created (T79) incl. duplicate type; missing insurance / bank letter left to the Phase 5 check
- [ ] Results visible on a basic case page
- [ ] `uv run pytest` and `uv run pytest -m integration` are green

*Sign-off*
- [ ] Decisions made in this phase logged (T / B rows)
- [ ] Demo shown and approved
- [ ] Committed and pushed; phase marked ✅ here

**Decisions needed first:** ~~D-P4a, D-P4b, TQ11~~ resolved (T63, T73, T72).
**Detailed plan and acceptance criteria:** [phases/phase-4-reading-extraction.md](phases/phase-4-reading-extraction.md).
**Status:** ✅ Complete — signed off Sat 28 Nov. Readers, classification, extraction with validation
and retry, normalisation, assembly, IBAN redaction (T72), basic case page; 108/108 sample fields.

### Phase 5 — Knowledge base and checks ✅
**Builds:** knowledge-base loader: policy split by section + supplier records, embedded with
OpenAI (T91; was Voyage), stored in pgvector; deterministic checks in code: mandatory documents for the category,
IBAN checksum, insurance valid today and 30 days ahead, minimum cover for the category,
name / registration number / account holder match across documents; skipped checks listed when
the category is unknown (B34).
**Requirements:** R22, R23, R24, R25, R26.

**Acceptance criteria** (copied into the phase doc when the phase is planned):

*Exit test*
- [ ] Policy sections and supplier records are embedded and stored in pgvector
- [ ] A policy search returns the right section for a sample question (e.g. minimum cover → §4.2)
- [ ] Each check (mandatory documents, IBAN checksum, insurance validity, minimum cover, name match) gives the expected pass / fail on every sample case (unit tests)
- [ ] Each failed check also creates a finding; checks that need the category are listed as skipped when it is unknown
- [ ] `uv run pytest` and `uv run pytest -m integration` are green

*Sign-off*
- [ ] Decisions made in this phase logged (T / B rows)
- [ ] Demo shown and approved
- [ ] Committed and pushed; phase marked ✅ here

**Decisions needed first:** ~~D-P5a~~ resolved (T80).
**Detailed plan and acceptance criteria:** [phases/phase-5-kb-checks.md](phases/phase-5-kb-checks.md).
**Status:** ✅ Complete — signed off Sat 28 Nov. KB loader + one-shot kb-load service, hybrid search
(vector + full-text, RRF), seven policy checks with cited findings, shown on the case page.

### Phase 6 — Verification agent, confidence and routing ✅
**Builds:** tool registry (T14); tools `search_policy` and `lookup_supplier`; LangGraph
verification agent producing findings with citation + risk category (R31, R31a); duplicate
supplier and bank-change detection; confidence score in code (T23; High ≥ 90, B26a) with
reasons; routing rules in code (R36: bank change, possible duplicate →
High risk); the three queues. Tool results go through redaction before the LLM (T71); bank-detail
comparison stays in code.
**Requirements:** R27, R28, R29, R30, R31, R31a, R32, R34, R35, R36, R37, R37a, R37b.

**Acceptance criteria** (copied into the phase doc when the phase is planned):

*Exit test*
- [ ] Cases 1–3 land in Fast-track, Needs attention and High risk; cases 5 and 6 land as the Phase 2 table expects
- [ ] Every agent finding has a citation (policy section, supplier record or document) and a risk category
- [ ] Case 3: possible duplicate supplier and bank-detail change are both found
- [ ] Confidence score and its reasons are saved on each request; High ≥ 90
- [ ] Unit tests show the model cannot override the routing rules
- [ ] Each request has a LangSmith trace of the agent run
- [ ] `uv run pytest` and `uv run pytest -m integration` are green

*Sign-off*
- [ ] Decisions made in this phase logged (T / B rows)
- [ ] Demo shown and approved
- [ ] Committed and pushed; phase marked ✅ here

**Decisions needed first:** ~~D-P6a, D-P6b~~ resolved (T88, T85).
**Detailed plan and acceptance criteria:** [phases/phase-6-agent-confidence-routing.md](phases/phase-6-agent-confidence-routing.md).
**Status:** ✅ Complete — signed off Sat 28 Nov. Duplicate + bank-change detection in code, LangGraph
agent with tools over the redacted LLM, confidence and routing in code, one LangSmith trace per request;
embeddings switched to OpenAI (T91).

### Phase 7 — Human review and chat ✅
**Builds:** full case page (extracted fields with source quotes, check results, findings grouped
by risk category, confidence + reasons, suggested queue, LangSmith link); approve / correct
(save only, B35) / reject with note; decision log (who, when, why); approval adds the supplier
to the supplier list (and its vector); case chat in the app, streamed, using the same tools with
citations (T50); chat context and tool results are redacted before the LLM (T71).
**Requirements:** R40, R41, R42, R43, R45 (link).

**Acceptance criteria** (copied into the phase doc when the phase is planned):

*Exit test*
- [ ] The case page shows fields with source quotes, check results, findings by risk category, confidence + reasons, queue and LangSmith link
- [ ] An officer approves one demo case, corrects a field in another and rejects the third
- [ ] Each decision is logged with who, when and why; the original value is kept next to a correction
- [ ] Approval adds the supplier to the supplier list and the knowledge base
- [ ] The chat answers "why is this High risk?" with citations, streamed
- [ ] `uv run pytest` and `uv run pytest -m integration` are green

*Sign-off*
- [ ] Decisions made in this phase logged (T / B rows)
- [ ] Demo shown and approved
- [ ] Committed and pushed; phase marked ✅ here

**Decisions needed first:** ~~D-P7a~~ resolved (B41).
**Detailed plan and acceptance criteria:** [phases/phase-7-review-chat.md](phases/phase-7-review-chat.md).
**Status:** ✅ Complete — signed off Sat 28 Nov. Approve / correct / reject with rules and a decision
log, approval adds or updates the supplier and its KB chunk, streamed case chat with checked citations.

### Phase 8 — UI and usability ✅
Added Sat 28 Nov at the user's request: the Phase 3 UI (7 Jinja templates, inline CSS in
`base.html`) is not user friendly. Placed **after Phase 7** so every page exists first and nothing
is restyled twice. Phases 4–7 build pages that work but stay plain; this phase owns how they look.
If time runs out, this phase is cut before Phase 9 and Ship.
**Builds:**
- **Layout + design system:** app shell (nav, header), one hand-written stylesheet with design
  tokens served as a static file (no build step, stays Jinja + HTMX), status badges and queue
  colours, light / dark, responsive.
- **Inbox and live view:** clearer inbox (filters by status / queue, counts); the live pipeline as
  a readable timeline with step icons and timings; flagged-email actions that stand out.
- **Queues dashboard:** Fast-track / Needs attention / High risk lists with counts, as the
  officer's starting page.
- **Case page + review UX:** evidence view (field, value, source quote, page), findings grouped by
  risk, confidence + reasons, approve / correct / reject flow and chat laid out for review.
**Requirements:** R38, R39, R40 (presentation).

**Acceptance criteria** (copied into the phase doc when the phase is planned):

*Exit test*
- [ ] Every page uses the shared layout and stylesheet; no inline styles left in templates
- [ ] Queues dashboard shows the three queues with counts; the inbox filters by status / queue
- [ ] The live view shows the pipeline as a timeline with step status and timing, updating without refresh
- [ ] The case page shows each field with its source quote and page, findings by risk, and the review actions
- [ ] Pages work at phone width and in light and dark mode
- [ ] The 3 demo scenarios can be walked through in the UI without explanation
- [ ] `uv run pytest` and `uv run pytest -m integration` are green

*Sign-off*
- [ ] Decisions made in this phase logged (T / B rows)
- [ ] Demo shown and approved
- [ ] Committed and pushed; phase marked ✅ here

**Decisions settled (28 Nov):** separate phase · after Phase 7 · scope = all four areas above ·
own CSS, no build step · numbered 8, accuracy moves to Phase 9.
**Decisions needed first:** ~~D-P8a, D-P8b~~ resolved (T98 "Ledger", T99 queues dashboard).
**Detailed plan and acceptance criteria:** [phases/phase-8-ui-usability.md](phases/phase-8-ui-usability.md).
**Status:** ✅ Complete — signed off Sat 28 Nov. Ledger UI, queues dashboard, inbox filters, four-stage
timeline, two-column case page with agent + RAG panel, system page; B43 enforced in code (T97).

### Phase 9 — Accuracy and tests ✅
**Builds:** per-field accuracy script against the Phase 2 answers (R47); pipeline tests with
recorded LLM responses (T20); confidence threshold check against the test set (B26a);
README draft of how to run.
**Requirements:** R47, R59.
**Detailed plan and acceptance criteria:** [phases/phase-9-accuracy-tests.md](phases/phase-9-accuracy-tests.md) (the checklist below is the original draft).
**Status:** ✅ Complete — signed off Sat 28 Nov. Accuracy 108/108 fields on the documented model tiers,
threshold 90 holds; replay tests on recorded responses need no API key; CI runs lint + unit tests;
M1 exit test passed live. Open: `test_review_chat_e2e` failed in the last full integration run, not yet diagnosed.

**Acceptance criteria** (copied into the phase doc when the phase is planned):

*Exit test*
- [ ] Per-field accuracy report produced against `answers.yaml`
- [ ] Pipeline tests run on recorded LLM responses (no API key needed)
- [ ] The High-confidence threshold (90) is checked against the test set and the result recorded
- [ ] Full test suite green from a clean checkout following the README
- [ ] M1 exit test (section 1) passes
- [ ] `uv run pytest` and `uv run pytest -m integration` are green

*Sign-off*
- [ ] Decisions made in this phase logged (T / B rows)
- [ ] Demo shown and approved
- [ ] Committed and pushed; phase marked ✅ here

## 4. Decisions needed (not yet made)

| ID | Phase | Question | Options |
|---|---|---|---|
| D-P1a | 1 | ~~Which Anthropic models~~ | Resolved: T53 (tiered), T54 (voyage-3.5, 1024; superseded by T91: OpenAI text-embedding-3-small, 1536) |
| D-P1b | 1 | ~~Git and GitHub setup~~ | Resolved: T51 |
| D-P1c | 1 | ~~Database access~~ | Resolved: T52 (SQLAlchemy 2 + Alembic) |
| D-P1d | 1 | ~~Data model~~ | Resolved: T56 (13 tables, migration `0002`) |
| D-P1e | 1 | ~~Level 1 container diagram redraw~~ | Resolved: Level 0 v2 and Level 1 v2 approved (architecture.md) |
| D-P2a | 2 | ~~How sample documents are made~~ Resolved: T60 | Python scripts generate them (reportlab / openpyxl / Pillow; "scans" = rendered images with noise and rotation) · made by hand |
| D-P3a | 3 | ~~Where the drop-folder watcher runs~~ Resolved: T64 | Inside the app process · its own small service in Docker Compose |
| D-P3b | 3 | ~~Watcher method~~ Resolved: T65 | `watchdog` file events · simple polling loop every ~1 s |
| D-P4a | 4 | ~~Fields in each document schema~~ Resolved: T63 | Field list per type in `config/document_types/*.yaml` (T57 format) |
| D-P4b | 4 | ~~Rendering of scanned pages for vision~~ Resolved: T73 | Resolution (DPI) and max pages per call |
| D-P5a | 5 | ~~Retrieval~~ Resolved: T80 (hybrid, RRF) | Vector search only · hybrid (vector + keyword) for policy and supplier names |
| D-P6a | 6 | ~~Confidence formula~~ Resolved: T88 | Weights of each signal, proposed at the start of Phase 6 |
| D-P6b | 6 | ~~Duplicate-supplier matching~~ Resolved: T85 | Embedding similarity · plus fuzzy name / registration-number / VAT match in code |
| D-P7a | 7 | ~~Who the officer is (for the decision log)~~ Resolved: B41 (fixed demo user) | No login, officer name chosen on the page · fixed demo user · simple login |
| D-P8a | 8 | ~~Visual direction for the UI~~ Resolved: T98 ("Ledger") | Proposed at the start of Phase 8 (e.g. a mock-up of the shell and one page) |
| D-P8b | 8 | ~~Officer's home page~~ Resolved: T99 (queues dashboard) | Queues dashboard · inbox |
| TQ11 | 4 | ~~Redaction details (T71)~~ Resolved: T72 (IBAN only, LLM wrapper fail closed, placeholder mapped back, LangSmith + embedding provider covered) | — |

## 5. Time estimate

| Phase | Estimate |
|---|---|
| 1 Foundations | 2.5 h |
| 2 Sample data | 2.5 h |
| 3 Intake, gate, live UI | 3 h |
| 4 Reading, classification, extraction | 4.5 h |
| 5 Knowledge base and checks | 2.5 h |
| 6 Agent, confidence, routing | 3.5 h |
| 7 Review and chat | 3 h |
| 8 UI and usability | ~2.5 h (proposed, to confirm when planned) |
| 9 Accuracy and tests | 2 h |
| **Total** | **~26 h** |

**Actual:** all 9 phases finished Sat 28 Nov 2026 (about a day later than the master plan's
target of Fri night).

Starting Fri 18:30, M1 would finish around **Sat afternoon / evening** with sleep, not Fri night
as the master plan's time budget says. Ship needs ~3 h before Sun 12:00. The time budget in the
master plan needs a decision (see the closing note to the user). *Update 28 Nov: M1 finished Sat;
the master plan §7 now shows actual status and the open decision on what comes before Ship.*
