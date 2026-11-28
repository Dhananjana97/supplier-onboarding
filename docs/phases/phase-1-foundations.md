# M1 · Phase 1 — Foundations

**Status:** ✅ Complete — signed off Sat 28 Nov 2026. All 11 tasks done, exit test passes, every
acceptance box ticked.
Part of [m1-plan.md](../m1-plan.md). Decisions: [technical-decisions.md](../technical-decisions.md).

## Goal

Everything later phases build on: the running stack, configuration, the database with all
tables, LLM and embedding access, tracing, and a test setup with unit and integration tests.

## Acceptance criteria

Phase 1 is complete when every box is ticked.

**Exit test** — all pass (Sat 28 Nov): 33 unit and 15 integration tests green, trace visible in
LangSmith project `supplier-onboarding`.
- [x] `docker compose up -d --build` → http://localhost:8010 shows database, RabbitMQ and worker OK
- [x] A ping task goes through RabbitMQ to the worker
- [x] All domain tables exist after `alembic upgrade head`; each model can be saved and read back
- [x] One live Claude call and one Voyage embedding succeed (embeddings now OpenAI, T91); the Claude call appears in LangSmith
- [x] `uv run pytest` and `uv run pytest -m integration` are green

**Sign-off**
- [x] D-P1e — redrawn Level 1 diagram approved; Level 0 updated from webhook to drop folder
  ([architecture.md](../architecture.md))
- [x] T58 — separate `onboarding_test` database for integration tests approved
- [x] Assumed model choices (table at the end of this page) confirmed — kept as built
- [x] Decisions made in this phase logged (T51–T56, T58, T59)
- [x] README "How to run" written
- [x] Demo shown and approved (Sat 28 Nov)
- [x] Committed and pushed; phase marked ✅ in [m1-plan.md](../m1-plan.md)

## How tests run (applies to every phase)

- **Unit tests** — `uv run pytest` — no services needed; LLM / embeddings replaced by fakes.
- **Integration tests** — `docker compose up -d --build` then `uv run pytest -m integration` —
  against the real Postgres, RabbitMQ and worker; live API tests skip when a key is missing.
- Both suites run **at the end of each phase**, before the demo and sign-off (tests are still written with the code).

## Tasks

| # | Task | Files | Tests | Status |
|---|---|---|---|---|
| 1 | Project skeleton: uv, Python 3.13, ruff, pytest (unit / integration markers), `.gitignore`, `.env.example`, data folders | `pyproject.toml`, `.python-version`, `.gitignore`, `.env.example`, `data/*/.gitkeep` | — | ✅ Done |
| 2 | Settings from environment: model per role (T53), embeddings (T54), URLs, tracing switch | `src/onboarding/config.py` | unit: `tests/test_config.py` (3) | ✅ Done |
| 3 | Database engines (async for the app, sync for workers, psycopg 3), Alembic with first migration enabling pgvector | `src/onboarding/db.py`, `alembic.ini`, `migrations/env.py`, `migrations/versions/0001_enable_pgvector.py` | integration: pgvector installed | ✅ Done |
| 4 | Celery on RabbitMQ (acks late, prefetch 1, no result backend, one queue) + `ping` task | `src/onboarding/worker/celery_app.py`, `src/onboarding/worker/tasks.py` | unit: ping runs locally · integration: ping reaches a worker | ✅ Done |
| 5 | FastAPI app: status page + `/health` (database, broker, worker count) | `src/onboarding/web/app.py`, `web/health.py`, `web/templates/` | unit: `tests/test_health.py` (3) · integration: `/health` all up | ✅ Done |
| 6 | LLM wrapper (role → model, text + structured output, refusal / cut-off errors, LangSmith wrap) and Voyage embedder (batching, dimension check; replaced by the OpenAI embedder, T91) | `src/onboarding/llm/client.py`, `llm/embeddings.py` | unit: `tests/test_llm.py` (9) · integration: live call + embedding (skip without key) | ✅ Done |
| 6a | Code layers (T55): `domain/` (pure rules), `application/` (use cases), `infrastructure/` (config, db, llm), `web/` and `worker/` thin; architecture test enforcing the import rules | `src/onboarding/{domain,application,infrastructure}/` | unit: `tests/test_architecture.py` (3) | ✅ Done |
| 7 | **Data model** — status enums and value types in `domain/`; — SQLAlchemy ORM models for every table below in `infrastructure/`, migration `0002` | `src/onboarding/domain/enums.py`, `src/onboarding/infrastructure/models.py`, `migrations/versions/0002_domain_tables.py` | unit: enum values match the status table in architecture.md · integration: migration up/down; save + read each model; unique Message-ID enforced; vector column accepts 1024 dims | ✅ Done — `tests/integration/test_models.py` (8), `test_migrations.py` (2: down/up, no drift from the models) |
| 8 | Test fixtures: transactional DB session per test (rolled back), fake LLM and fake embedder shared by all tests | `tests/conftest.py`, `tests/fakes.py`, `tests/integration/conftest.py` | unit: `tests/test_fakes.py` (4) · used by task 7 tests. Integration DB is a separate `onboarding_test` database (T58) | ✅ Done |
| 9 | Live check with keys: one Claude call, one embedding, trace visible in LangSmith | `.env` (local only) | integration: `tests/integration/test_providers.py` | ✅ Done — Claude + Voyage (now OpenAI, T91) calls pass; a traced Claude call appears in LangSmith project `supplier-onboarding` (Sat 28 Nov) |
| 10 | README "How to run" section (start, URLs, tests) | `README.md` | — | ✅ Done |
| 11 | First commit and push to `Dhananjana97/supplier-onboarding` | — | full suite green before commit | ✅ Done (891a6cf, merged with GitHub initial commit in aecfaa0) |

Also open for this phase: **D-P1e** — approve the redrawn Level 1 diagram in
[architecture.md](../architecture.md).

## Data model (D-P1d) — approved, logged as T56

All tables have `id` (UUID), `created_at`, `updated_at`. Status columns use the values in the
architecture status table.

| Table | Key columns | Notes |
|---|---|---|
| **email** | `message_id` (unique), `from_address`, `to_address`, `subject`, `body_text`, `received_at`, `raw_path`, `status` (received · onboarding · not_onboarding · flagged · failed), `status_reason`, `gate_method` (rules · llm · officer) | One row per `.eml` file |
| **onboarding_request** | `email_id` (unique FK), `status` (pending · processing · fast_track · needs_attention · high_risk · approved · rejected · failed), `supplier_category` (nullable), `confidence_score`, `confidence_level` (high · low), `confidence_reasons` (JSON), `langsmith_trace_url` | One per onboarding email (B6) |
| **attachment** | `request_id` FK, `filename`, `content_type` (detected from bytes), `size_bytes`, `sha256`, `storage_path`, `status` (stored · extracting · extracted · unsupported · failed), `error` | Inline images skipped before saving |
| **page** | `attachment_id` FK, `page_number`, `markdown` (nullable), `image_path` (nullable), `doc_type` (registration_form · insurance_certificate · bank_letter · unknown), `classification_confidence`, `classification_reason` | One per PDF page / sheet / image (T33, T34) |
| **document** | `request_id` FK, `attachment_id` FK, `doc_type`, `first_page`, `last_page`, `classification_confidence`, `status` | Neighbouring same-type pages grouped (T35) |
| **extracted_field** | `document_id` FK, `name`, `value` (text), `normalised_value` (JSON), `confidence`, `source_quote`, `page_number`, `corrected_value`, `corrected_by`, `corrected_at`, `correction_note` | Original kept next to the correction (B35) |
| **check_result** | `request_id` FK, `check_name`, `outcome` (pass · fail · skipped), `detail` | Deterministic checks (Phase 5) |
| **finding** | `request_id` FK, `source` (check · agent · assembly), `risk_category` (compliance · financial_fraud · duplicate_supplier · data_quality; geopolitical dropped by B37), `severity`, `message`, `citation_kind` (policy · supplier · document), `citation_ref`, `citation_text` | Every finding cited and categorised (R31, R31a) |
| **pipeline_step** | `email_id` FK, `request_id` FK (nullable), `step`, `status` (started · done · failed), `detail` (JSON), `started_at`, `finished_at` | Feeds the live view (T48) |
| **decision** | `email_id` FK (nullable), `request_id` FK (nullable), `action` (approve · reject · correct · mark_onboarding · mark_not_onboarding), `officer`, `note` | Audit trail (R42) |
| **supplier** | `name`, `registration_number`, `vat_number`, `country`, `category`, `iban`, `account_holder`, `status`, `source_request_id` (nullable) | Existing supplier list + approved suppliers |
| **kb_chunk** | `kind` (policy_section · supplier), `ref` (e.g. `§4.2`, supplier id), `title`, `text`, `embedding` vector(1024) | Knowledge base for RAG (R26) |
| **chat_message** | `request_id` FK, `role` (officer · assistant), `content`, `citations` (JSON) | Case chat (R43) |

Points to check:
- **check_result and finding are separate**: a failed check also creates a finding (so the
  officer sees one list of findings), and the check table keeps pass / skipped results too.
- **Officer name** in `decision.officer` / `corrected_by` is plain text until D-P7a is decided.
- **Supplier vectors** live in `kb_chunk` (kind = supplier), not on the `supplier` table.

### Filled in while building task 7 — confirmed Sat 28 Nov (kept as built, logged in T56)

These were not in the approved table and were filled in during the build. Each can change
with a small migration (string columns, no native enums).

| Item | What was built | Alternatives |
|---|---|---|
| `finding.severity` values | high · medium · low | high · low only; no severity (risk category only) |
| `supplier.status` values | active · inactive | add *blocked*; no status column |
| `document.status` values | pending · extracted · failed | add *needs_review* |
| Status storage | Plain strings (`varchar(32)`) holding the enum value, no DB-level check | Native Postgres enums; strings + CHECK constraint |
| `supplier.onboarded_on` | Extra date column (when the supplier was added) | Drop it and use `created_at` |
