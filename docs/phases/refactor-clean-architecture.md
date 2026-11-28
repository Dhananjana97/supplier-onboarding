# Refactor — clean architecture with repositories

**Status:** DONE Sat 28 Nov — steps 1–9 complete on the branch; merge to `main` waits for the user.
Folder architecture approved by the user Sat 28 Nov; work on branch
`refactor/clean-architecture` (created Sat 28 Nov, 18:00). Decisions D-R1–D-R6 settled Sat 28 Nov
(below). Baseline before any move: 324 unit + 81 integration tests green.
Requested by the user on 28 Nov: follow the *idea* of a clean-architecture layout (domain →
application → infrastructure → presentation, repositories behind interfaces), not an exact
template; full refactor **with repositories**, **before the tool demo**; every entry point under
`presentation/`.
Related: [architecture.md](../architecture.md) (T55 layers) · [technical-decisions.md](../technical-decisions.md).

## Goal

Same behaviour, clearer structure. A reviewer opening `src/onboarding/` sees four layers, each
with one job. Use cases depend on interfaces (repositories, unit of work, LLM, embedder, storage,
document readers, dispatcher) — never on SQLAlchemy, Celery or a provider SDK. No feature
changes: the test suite, the replay recordings and the accuracy result come out unchanged.

## Starting point (measured 28 Nov)

- `domain/` is pure (enforced by `tests/test_architecture.py`) but flat: 24 files + `checks/`.
- `application/`: 17 modules; **14 use the ORM directly** — about 180 session / query calls
  (`verify_request` 25, `review` 22, `process_request` 19, `kb` 16, `chat` 14, …).
- `web/views.py` builds every page with **43 queries** of its own; `eval/collect.py` has 9.
- Interfaces are scattered: `LLM` in `infrastructure/llm/client.py`, `Embedder` in
  `infrastructure/llm/embeddings.py`, `Dispatcher` in `application/ports.py`.
- Entry points are scattered: `web/`, `worker/` (incl. the intake watcher, which is not a Celery
  worker), `kb/`, `eval/`.

## Decisions (settled Sat 28 Nov)

| ID | Question | Decision |
|---|---|---|
| D-R1 | What repositories return | **Domain entities** — plain dataclasses in `domain/entities/`, mapped to and from the ORM inside each repository |
| D-R2 | Transactions | **Unit of work** — `with uow:` gives the repositories one session; the use case calls `uow.commit()` |
| D-R3 | Page data | **Read-model queries** — read-only query interfaces in `application/queries/`, SQL in `infrastructure/database/queries/` |
| D-R4 | Wiring | **Plain composition root** — `presentation/bootstrap.py` builds the adapters; FastAPI `Depends()` in `presentation/web/dependencies.py`; no DI library |
| D-R5 | Command names | **New paths only** — `python -m onboarding.presentation.cli.kb load`, `python -m onboarding.presentation.cli.eval accuracy`; README, Compose, CI updated; no shims |
| D-R6 | Unit tests | **Fake in-memory repositories** + unit tests for the key use cases (intake, review, the routing path) |
| D-R7 | Gmail poller (added after the plan) | **`presentation/intake/gmail_poller.py`**, next to the folder watcher: both are ways an email enters |
| D-R8 | IMAP adapter + `MailboxClient` | Adapter → **`infrastructure/mailbox/imap.py`**; `MailboxClient` → **`domain/interfaces/mailbox.py`** (step 2) |
| D-R9 | Eval code in step 1 | **Move all of it in step 1**: CLI → `presentation/cli/eval.py`, `accuracy` / `runner` / `collect` → `application/evaluation/`; `collect.py` keeps its SQL until step 6 |
| D-R10 | How entity changes are saved | **Explicit `add()` / `update()`** on each repository; the use case changes the dataclass, calls `update()`, then `uow.commit()`; mapping in `mappers.py` (step 4) |
| D-R11 | Who opens the unit of work | **The use case**: entry points pass an unopened `UnitOfWork`; each top-level use case does `with uow:` and commits; `process_request` gets a factory (one UoW per file thread); helpers inside take the open one |
| D-R12 | Use-case errors (`ReviewError`, `NotFlagged`, `ChatError`, `AgentFailed`, `KbLoadBlocked`) | **Stay in application**, beside their use case; `domain/exceptions.py` keeps only adapter-contract errors |
| D-R13 | KB hybrid search | **Pulled into step 5**: `KnowledgeSearch` interface in `application/queries/`, SQL in `infrastructure/database/queries/`, injected into tools and chat |
| D-R14 | When application files move into `use_cases/`, `agent/` | **End of step 5**, after the rewire, as one mechanical move |
| D-R15 | Shape of the page read models | **TypedDicts** in `application/queries/dtos.py`: typed contracts, still dicts at runtime, so templates are unchanged |
| D-R16 | How the eval collector reads | **Through the repositories** (`collect_case` takes a `UnitOfWork`), not a separate read-model query |
| D-R17 | Unit-test files that mix layers | **Split by layer**: each test goes to the folder of the layer it tests |
| D-R18 | Sample-data generator tests | **`tests/unit/tooling/`**, beside the four layers |
| D-R19 | How strict "only bootstrap builds adapters" is | **Strict**: presentation modules other than `bootstrap.py` take only the settings and the Celery app from infrastructure, and no database / provider library; health probes → `infrastructure/health.py`, eval setup → `infrastructure/evaluation_setup.py`, IMAP connection and KB source files via bootstrap |

## Proposed folder architecture

The rule: **presentation → application → domain**, and **infrastructure implements
`domain/interfaces`**. `domain/` imports nothing outside itself; `application/` imports only
`domain/`; only `presentation/bootstrap.py` knows the concrete adapters.

```
src/onboarding/
│
├── domain/                              # 1. INNERMOST — pure Python, no I/O, no frameworks
│   ├── entities/                        #    case objects (D-R1); one file per aggregate
│   │   ├── email.py                     #      Email
│   │   ├── request.py                   #      OnboardingRequest, Attachment
│   │   ├── document.py                  #      Page, Document, ExtractedField
│   │   ├── verification.py              #      CheckResult, Finding
│   │   ├── decision.py                  #      Decision
│   │   ├── supplier.py                  #      Supplier
│   │   ├── knowledge.py                 #      KbSource, KbChunk
│   │   ├── step.py                      #      PipelineStep
│   │   └── chat.py                      #      ChatMessage
│   ├── rules/                           #    business rules, grouped by pipeline stage
│   │   ├── intake/                      #      email.py, gate.py, file_type.py
│   │   ├── extraction/                  #      document_schema.py, extraction.py, normalise.py,
│   │   │                                #      pages.py, grouping.py, assembly.py
│   │   ├── verification/                #      checks/ (base, documents, insurance, bank),
│   │   │                                #      duplicates.py, bank_change.py, names.py, iban.py,
│   │   │                                #      policy.py, retrieval.py, agent_findings.py,
│   │   │                                #      confidence.py, routing.py
│   │   └── review/                      #      review.py, chat_citations.py, stream_restore.py
│   ├── interfaces/                      #    contracts the outer layers implement (Protocols)
│   │   ├── repositories.py              #      EmailRepository, RequestRepository,
│   │   │                                #      DocumentRepository, VerificationRepository,
│   │   │                                #      DecisionRepository, SupplierRepository,
│   │   │                                #      KnowledgeBaseRepository, StepRepository,
│   │   │                                #      ChatRepository
│   │   ├── unit_of_work.py              #      UnitOfWork (exposes the repositories, commit)
│   │   ├── llm.py                       #      LLM, ToolTurn            ← infrastructure/llm/client.py
│   │   ├── embedder.py                  #      Embedder                 ← infrastructure/llm/embeddings.py
│   │   ├── storage.py                   #      FileStorage              ← infrastructure/storage.py
│   │   ├── readers.py                   #      DocumentReader, EmlParser
│   │   └── dispatcher.py                #      Dispatcher               ← application/ports.py
│   ├── enums.py
│   ├── redaction.py                     #    IBAN redaction rules (T72)
│   └── exceptions.py                    #    new: domain errors (e.g. NotAllowed, ReplayMiss base)
│
├── application/                         # 2. USE CASES — orchestrate domain + interfaces
│   ├── use_cases/
│   │   ├── intake_email.py              #      ← application/intake.py
│   │   ├── gate_email.py                #      ← application/gate.py
│   │   ├── create_request.py            #      ← application/requests.py
│   │   ├── process_request.py           #      the pipeline, calling the stages below
│   │   ├── stages/
│   │   │   ├── read_files.py            #      ← application/reading.py
│   │   │   ├── classify_pages.py        #      ← application/classify.py
│   │   │   ├── extract_documents.py     #      ← application/extract.py
│   │   │   ├── run_checks.py            #      ← application/run_checks.py
│   │   │   └── verify_request.py        #      duplicates, bank change, agent, confidence, routing
│   │   ├── review_case.py               #      approve / correct / reject ← application/review.py
│   │   ├── decide_flagged_email.py      #      ← application/flagged.py
│   │   ├── chat_about_case.py           #      ← application/chat.py
│   │   └── load_knowledge_base.py       #      ← application/kb.py (load part)
│   ├── agent/                           #    the agent harness
│   │   ├── graph.py                     #      LangGraph tool loop ← application/agent.py
│   │   ├── tools/                       #      tool registry: one module = one tool
│   │   │   ├── __init__.py              #        Tool, ToolContext, all_tools()
│   │   │   ├── search_policy.py
│   │   │   └── lookup_supplier.py       #        (the new tool demo goes here)
│   │   └── prompts/                     #      agent.txt, chat.txt, classify.txt, extract.txt, retry.txt
│   ├── queries/                         #    read models for pages and the eval (D-R3)
│   │   ├── interfaces.py                #      CaseQueries, InboxQueries, DashboardQueries,
│   │   │                                #      EmailLiveQueries, SystemQueries
│   │   └── dtos.py                      #      CaseView, InboxRow, QueueSummary, …
│   ├── evaluation/                      #    accuracy method ← eval/accuracy.py, runner.py, collect.py
│   ├── steps.py                         #    step recording helper ← application/steps.py
│   └── dtos.py                          #    use-case inputs / outputs
│
├── infrastructure/                      # 3. ADAPTERS — concrete external tools and I/O
│   ├── database/
│   │   ├── connection.py                #      engine, sessions           ← infrastructure/db.py
│   │   ├── models.py                    #      SQLAlchemy ORM models      ← infrastructure/models.py
│   │   ├── mappers.py                   #      ORM ↔ domain entities (D-R1)
│   │   ├── unit_of_work.py              #      SqlAlchemyUnitOfWork (D-R2)
│   │   ├── repositories/                #      one SqlAlchemy…Repository per interface
│   │   └── queries/                     #      read-model SQL (D-R3) + hybrid search for the KB
│   ├── llm/
│   │   ├── anthropic_client.py          #      AnthropicLLM               ← llm/client.py
│   │   ├── redacting.py                 #      RedactingLLM
│   │   ├── recording.py                 #      RecordingLLM / RecordingEmbedder
│   │   └── openai_embedder.py           #      OpenAIEmbedder             ← llm/embeddings.py
│   ├── readers/                         #      pdf, xlsx, csv, image, common + eml.py ← eml_reader.py
│   ├── queue/
│   │   ├── celery_app.py                #      Celery app + RabbitMQ      ← worker/celery_app.py
│   │   └── celery_dispatcher.py         #      implements Dispatcher      ← worker/dispatch.py
│   ├── storage/local_files.py           #      FileStorage on the volume  ← infrastructure/storage.py
│   └── config/
│       ├── settings.py                  #      ← infrastructure/config.py
│       ├── document_types.py            #      YAML schemas loader
│       ├── gate_config.py
│       └── kb_sources.py
│
└── presentation/                        # 4. OUTERMOST — every way into the system
    ├── bootstrap.py                     #    composition root (D-R4): builds UoW, LLM, embedder, …
    ├── web/
    │   ├── main.py                      #      FastAPI app + router registration ← web/app.py
    │   ├── dependencies.py              #      Depends() wiring
    │   ├── routes/
    │   │   ├── pages.py                 #        GET pages: queues, inbox, email, case, system
    │   │   ├── actions.py               #        approve / correct / reject, mark flagged email
    │   │   ├── streams.py               #        SSE: live pipeline view, chat stream
    │   │   └── health.py                #        /health                     ← web/health.py
    │   ├── view_helpers.py              #      tone, label, timeline grouping ← web/views.py (display part)
    │   ├── templates/                   #      unchanged Jinja templates
    │   └── static/                      #      app.css, htmx.min.js, icons.svg
    ├── worker/
    │   └── tasks.py                     #      Celery tasks: process_email, process_request
    ├── intake/
    │   └── watcher.py                   #      folder watcher                ← worker/watcher.py
    └── cli/
        ├── kb.py                        #      kb load                       ← kb/__main__.py
        └── eval.py                      #      eval accuracy                 ← eval/__main__.py

tests/
├── unit/                                #    fast, no services
│   ├── domain/                          #      checks, confidence, routing, extraction rules, …
│   ├── application/                     #      use cases with fake repositories (D-R6)
│   ├── infrastructure/                  #      readers, LLM wrappers, recording, config
│   ├── presentation/                    #      UI helpers, templates, contrast
│   └── test_architecture.py             #      layer rules for all four layers
├── fakes/                               #    fake LLM, fake embedder, in-memory repositories + UoW
├── integration/                         #    real database, replay recordings, live (unchanged tests)
└── recordings/                          #    unchanged

alembic/                                 #    renamed from migrations/ (env.py → new models path)
```

### Where each current folder goes

| Today | After |
|---|---|
| `domain/*.py` (24 files) | `domain/rules/<stage>/`, `domain/enums.py`, `domain/redaction.py` |
| `domain/checks/` | `domain/rules/verification/checks/` |
| — | `domain/entities/` (new), `domain/interfaces/` (new), `domain/exceptions.py` (new) |
| `application/*.py` | `application/use_cases/` (+ `stages/`), `application/agent/`, `application/steps.py` |
| `application/ports.py` | `domain/interfaces/dispatcher.py` |
| `application/tools/`, `prompts/` | `application/agent/tools/`, `application/agent/prompts/` |
| `infrastructure/db.py`, `models.py` | `infrastructure/database/connection.py`, `models.py` |
| — | `infrastructure/database/mappers.py`, `unit_of_work.py`, `repositories/`, `queries/` (new) |
| `infrastructure/llm/` | `infrastructure/llm/` (files renamed; interfaces moved to `domain/interfaces/`) |
| `infrastructure/eml_reader.py` | `infrastructure/readers/eml.py` |
| `infrastructure/config.py`, `document_types.py`, `gate_config.py`, `kb_sources.py` | `infrastructure/config/` |
| `infrastructure/storage.py` | `infrastructure/storage/local_files.py` (protocol → `domain/interfaces/storage.py`) |
| `web/app.py` | `presentation/web/main.py` + `routes/` |
| `web/views.py` | data → `application/queries/` + `infrastructure/database/queries/`; display helpers → `presentation/web/view_helpers.py` |
| `web/health.py`, `templates/`, `static/` | `presentation/web/` |
| `worker/celery_app.py`, `dispatch.py` | `infrastructure/queue/` |
| `worker/tasks.py` | `presentation/worker/tasks.py` |
| `worker/watcher.py` | `presentation/intake/watcher.py` |
| `kb/__main__.py`, `eval/__main__.py` | `presentation/cli/kb.py`, `presentation/cli/eval.py` |
| `eval/accuracy.py`, `runner.py`, `collect.py` | `application/evaluation/` |
| `tests/test_*.py` (19 files) | `tests/unit/<layer>/` |
| `tests/fakes.py` | `tests/fakes/` (+ in-memory repositories) |
| `migrations/` | `alembic/` |

### Commands after the move (D-R5)

| What | Command |
|---|---|
| Web app | `uvicorn onboarding.presentation.web.main:app` |
| Worker | `celery -A onboarding.infrastructure.queue.celery_app worker` (tasks registered from `presentation/worker/tasks.py`) |
| Intake watcher | `python -m onboarding.presentation.intake.watcher` |
| Load the knowledge base | `python -m onboarding.presentation.cli.kb load` |
| Accuracy report | `python -m onboarding.presentation.cli.eval accuracy [--record DIR \| --replay DIR]` |

## Tasks (after approval)

Each step ends green (`uv run pytest`) before the next starts.

| # | Task | Status |
|---|---|---|
| 1 | Move entry points to `presentation/` (web routes split, worker, intake, cli), Celery app + dispatcher to `infrastructure/queue/`; update Dockerfile, Compose, CI, README | ✅ 28 Nov — 325 unit + 81 integration green, replay 108/108. `web/views.py` sits at `presentation/web/views.py` until step 6; `dependencies.py` holds templates, session factory and dispatcher (no `Depends()` yet, step 5); architecture test now also stops `infrastructure/` importing `presentation/`. Dockerfile and CI needed no change |
| 2 | Group `domain/` into `rules/<stage>/`; move the LLM, embedder, storage, reader and dispatcher protocols into `domain/interfaces/`; add `exceptions.py` | ✅ 28 Nov — 325 unit + 81 integration green, replay 108/108. Also `MailboxClient` → `domain/interfaces/mailbox.py`, IMAP adapter → `infrastructure/mailbox/imap.py` (D-R8), `LLMRole` → `domain/interfaces/llm.py`. `exceptions.py` holds the errors adapters raise and use cases catch (`LLMError`, `LLMRefusal`, `ReadError`, `EmlError`, `MailboxError`); use-case errors (`ReviewError`, `NotFlagged`, `ChatError`) wait for step 5. `DocumentReader` / `EmlParser` are defined but not yet injected (step 5) |
| 3 | Domain entities + repository and unit-of-work interfaces | ✅ 28 Nov — 14 entities in 9 files; 9 repository interfaces + `UnitOfWork`; `DuplicateEmail` added to `exceptions.py` (replaces catching `IntegrityError` in intake). KB search left out of the repository: it is a read-model query (D-R3, step 6). Test checks each entity against its table. 342 unit + 81 integration green |
| 4 | `infrastructure/database/`: connection, models, mappers, SqlAlchemy repositories, unit of work | ✅ 28 Nov — `db.py` → `database/connection.py`, `models.py` → `database/models.py`; one generic field-by-field mapper (JSON values deep-copied both ways, so in-place changes need `update()`); 9 `Sql…Repository` classes + `SqlAlchemyUnitOfWork` (rolls back whatever is not committed on exit); duplicate Message-ID detected in a savepoint → `DuplicateEmail`. 14 new repository tests on real Postgres. 342 unit + 95 integration green, replay 108/108. Use cases not switched yet (step 5) |
| 5 | Rewire use cases one by one (intake → gate → create request → stages → verify → review → flagged → chat → load KB), tests after each | ✅ 28 Nov — 5a: every use case on the UoW (D-R11), adapters injected through domain interfaces, `presentation/bootstrap.py` composition root, KB search SQL in `infrastructure/database/queries/` (D-R13); 5b: files moved into `use_cases/`, `use_cases/stages/`, `agent/` (D-R14). 342 unit + 95 integration green, replay 108/108 (prompts byte-identical). Placed by me, open to change: storage keys and the fallback Message-ID in `domain/rules/intake/`; the prompt loader in `agent/prompts/__init__.py`; the search functions in `application/queries/knowledge.py`; `PipelineDeps` (what the pipeline is given) in `evaluation/runner.py`; `application/dtos.py` not created (nothing needs it yet). Still open: `application/` imports `langsmith` for the run traces; `views.py` and `evaluation/collect.py` still query the ORM (step 6) |
| 6 | Read-model queries for the pages and the eval collector; `view_helpers.py` | ✅ 28 Nov — `InboxQueries`, `DashboardQueries`, `EmailLiveQueries`, `CaseQueries` (interfaces + TypedDicts in `application/queries/`, SQL in `infrastructure/database/queries/`); `views.py` → `view_helpers.py` (labels, tones, timeline, chat HTML, page assembly); approval verdict via the new `review_case.approval_status` use case; eval collector on the repositories (D-R16). Architecture test has no exceptions left. Every page rendered byte-identical before/after on the live stack except one: the email page now lists attachments in arrival order (was database row order). `SystemQueries` not created: the system page reads no tables. 342 unit + 100 integration green, replay 108/108 |
| 7 | `tests/unit/<layer>/`, `tests/fakes/` with in-memory repositories; unit tests for intake, review, routing path; architecture test for all four layers | ✅ 28 Nov — 19 unit-test files → 43 files under `tests/unit/{domain,application,infrastructure,presentation,tooling}/` (mixed files split per test, D-R17; whole files copied as they were); same 342 tests (names checked against HEAD), only the `# ── section ──` headers of the old mixed files dropped (each section is now a file). `tests/fakes/` package: FakeLLM, FakeEmbedder, FakeDispatcher, MemoryStorage, FakeMailbox, in-memory repositories + `InMemoryUnitOfWork` (D-R6), with tests that it behaves like the SQL one. New use-case unit tests: intake (3), review (7), routing path (3). Architecture test: four layers + composition-root rule (D-R19). 360 unit + 100 integration green |
| 8 | Rename `migrations/` → `alembic/`; docs: architecture.md "Code layers", T rows for D-R1–D-R6, README project layout and commands | ✅ 28 Nov — `alembic/` (alembic.ini, Dockerfile updated; the `alembic` library still imports from site-packages); T112–T118 in technical-decisions.md cover D-R1–D-R19, T55 marked superseded; architecture.md "Code layers" rewritten; README layout + command table. Not run per step (user, 28 Nov): the full check is step 9. **Open for the user:** `application/` still imports `langsmith` for the run traces (move behind a `Tracer` interface, or keep) |
| 9 | Full suite, replay tests, accuracy replay unchanged, live demo; merge to `main` on your approval | ✅ 28 Nov (merge waits for approval) — rebuilt stack healthy; lint clean; 360 unit + 100 integration green (7 replay tests); `eval accuracy --replay` 108/108, totals and every case identical to the committed report except timings; live on the stack (`test_verification_e2e`, Claude + OpenAI): 01 Fast-track (100), 02 Needs attention (15), 03 High risk (0), 05 Needs attention (20), 06 Needs attention (55; 75 on replay — live model variance, same queue) |

## Acceptance criteria

- [x] `application/` imports no SQLAlchemy, Celery or provider SDK; `domain/` imports nothing outside itself; only `presentation/bootstrap.py` builds concrete adapters — enforced by the architecture test
- [x] Every entry point lives under `presentation/`; Compose, Dockerfile, CI and README use the new commands
- [x] Fake in-memory repositories exist and the key use cases (intake, review, routing path) have unit tests with them
- [x] `uv run pytest` green; `uv run pytest -m integration` green (incl. the 7 replay tests, recordings unchanged)
- [x] `python -m onboarding.presentation.cli.eval accuracy --replay tests/recordings` gives the same 108/108
- [x] The 3 demo cases run live and route as before
- [x] Decisions logged (T rows); architecture.md "Code layers" updated
- [ ] Demo shown and approved; merged to `main` and pushed

## Estimate and risk

~6–7 h (domain entities + mappers, D-R1). It is Sat 18:00; the deadline is Sun 12:00, and the
tool demo (~1–1.5 h), README (~1.5 h) and recording still follow. The work is on a branch, so
`main` stays shippable: the branch can stop after any green step and be merged, or not merged.
Replay keys must not change: prompts and their order stay byte-identical, so moving files must not
change any text sent to the model (checked by the replay tests).
