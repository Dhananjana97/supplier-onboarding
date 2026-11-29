# Supplier Onboarding Agent

An agent that turns a supplier's onboarding email (with its attachments) into a checked,
scored and routed onboarding request for an officer to sign off.

## Architecture

An email goes through five stages. **AI is used only where it adds value:** plain code for
everything deterministic, a single LLM call where the task is fixed, and an agent only where the
next step depends on what it finds.

```mermaid
flowchart LR
    mail["📧 Email<br/>drop folder or Gmail (IMAP)"] --> gate["1 · Gate<br/>keyword rules,<br/>LLM only if unclear"]
    gate --> read["2 · Read + extract<br/>parse files (code) · classify pages (LLM)<br/>extract per document type (LLM)<br/>validate → retry once (code)"]
    read --> checks["3 · Checks (code)<br/>8 policy checks · duplicate +<br/>bank-change detection"]
    checks --> agent["4 · Verification agent<br/>LangGraph + tools over the<br/>knowledge base (RAG)"]
    agent --> route["5 · Confidence + routing (code)<br/>🟢 Fast-track · 🟠 Needs attention<br/>🔴 High risk"]
    route --> officer["👤 Officer<br/>approve · correct · reject<br/>case chat"]
```

| Running part | Job |
|---|---|
| `intake` / `gmail` | Read each new email, save it with its raw file, skip a known Message-ID, queue it |
| `rabbitmq` + `worker` (Celery) | Run the gate and the whole pipeline; scale by adding workers |
| `app` (FastAPI + HTMX + SSE) | Queues dashboard, inbox, live pipeline view, case page, review actions, streamed chat |
| Postgres + pgvector | All case data, plus the knowledge base: policy sections and supplier records (hybrid vector + full-text search) |
| `kb-load` | Loads the policy and supplier list into the knowledge base at start-up |
| Claude · OpenAI · LangSmith | LLM (provider and model set by config) · embeddings · one trace per case |

**What the knowledge base adds.** The agent searches the onboarding policy and the existing
supplier list. It finds suppliers already on file under a similar name, and the policy sections
that apply to anything unusual. Every finding it reports must cite a policy section, a supplier
record or a file in the case. Code checks each citation and drops findings whose source does not
exist. The case chat uses the same tools and the same citation check.

**Code layout.** Four layers, with dependencies pointing inwards (domain ← application ←
infrastructure / presentation), enforced by a test. See [Project layout](#project-layout) and the
full diagrams, workflow and statuses in [docs/architecture.md](docs/architecture.md).

## How to run

**Needs:** Docker with Compose, and [uv](https://docs.astral.sh/uv/) for running tests locally.

1. Copy the example settings and add your keys:
   ```bash
   cp .env.example .env
   ```
   `ANTHROPIC_API_KEY` (Claude) and `OPENAI_API_KEY` (embeddings) are needed for the LLM steps.
   `LANGSMITH_TRACING=true` with `LANGSMITH_API_KEY` turns on tracing.
2. Start everything (app, Celery worker, intake watcher, RabbitMQ, Postgres with pgvector):
   ```bash
   docker compose up -d --build
   ```
   The app runs database migrations on start, and the one-shot `kb-load` service loads the
   policy and the supplier list into the knowledge base (needs `OPENAI_API_KEY`; safe to re-run:
   `docker compose run --rm kb-load`).

| What | Where |
|---|---|
| Queues dashboard (home) | http://localhost:8010 |
| Inbox (live) | http://localhost:8010/inbox |
| System (health, queues, workers) | http://localhost:8010/status |
| Health JSON | http://localhost:8010/health |
| RabbitMQ console | http://localhost:15672 (guest / guest) |
| Postgres | `localhost:5433`, database / user / password `onboarding` |

Port 8010 can be changed with `APP_PORT` (for example `APP_PORT=8020 docker compose up -d`).

### Send an email to the system

Email arrives through a drop folder: copy an `.eml` file into `data/inbox/`. A real Gmail inbox
can feed the same folder (see [Connect a Gmail inbox](#connect-a-gmail-inbox-optional) below). The six sample emails are in `sample_data/emails/`:

```bash
cp sample_data/emails/01-clean-it-services.eml data/inbox/
```

Within a few seconds it appears in the inbox. Open it to watch the pipeline live: received →
gate (rules, or Claude when unclear) → request created → attachments stored → each file read,
pages classified, documents extracted → request assembled. *open case* shows the extracted fields
with their source quotes, the policy check results, the findings with the policy section or
supplier record they come from, the queue with its reasons, the confidence score with every
penalty, and a link to the LangSmith trace of the whole run. From there the officer approves,
corrects fields or rejects (with a note where required), and can ask the case chat questions such as
"Why is this High risk?" — the answer streams in with citations to the policy, supplier records and
files.
Emails the gate is unsure about wait for the officer's *Mark onboarding / not onboarding*.
Sending the same file twice is skipped (same Message-ID).

### Retries and the dead-letter queue

A pipeline task that fails is retried 3 times (about 10 s, 20 s, 40 s apart). If it still fails,
the email or request is marked *failed* and the message goes to the `onboarding.dlq` queue: see it
under *Queues* in the RabbitMQ UI at http://localhost:15672 (guest / guest). Upgrading a stack
started before this change: the old `onboarding` queue has no dead-letter settings, so remove it
once (`docker compose down -v`, or delete the empty queue in the RabbitMQ UI) before starting the
new version (T121).

### Connect a Gmail inbox (optional)

The app can read a real Gmail inbox without being deployed: a `gmail` service **pulls** unread
mail over IMAP every 15 seconds, so no public URL or webhook is needed. Each message is written
to `data/inbox/` as an `.eml` file and marked read; from there it runs exactly like a dropped file.
The app keeps its own copy of every email, so cases still open if the mail is later deleted in
Gmail or the password is revoked.

1. Create a **new Gmail account for the demo** (not your own: every email in it reaches the gate,
   and only IBANs are redacted before an LLM call).
2. Turn on **2-step verification**, then create an **App Password**
   (Google Account → Security → App passwords).
3. In `.env`, set `IMAP_USER` (the address) and `IMAP_PASSWORD` (the 16-character App Password).
   `IMAP_POLL_SECONDS` changes the interval (default 15).
4. Start the stack with the Gmail service:
   ```bash
   docker compose --profile gmail up -d --build
   ```
5. Send an email with attachments to that address. It shows up in the inbox page within one poll.
   A first email from a new sender can land in **Spam**: mark it *Not spam* (only `INBOX` is read).

Logs: `docker compose logs -f gmail`. A wrong password or no network is logged and retried with
back-off (up to 5 minutes); the password is never logged. Check the login without touching any
mail: `uv run pytest -m gmail`. Revoke the App Password when the demo is over.

## Tests

[![tests](https://github.com/Dhananjana97/supplier-onboarding/actions/workflows/tests.yml/badge.svg)](https://github.com/Dhananjana97/supplier-onboarding/actions/workflows/tests.yml)

```bash
uv sync
```

Unit tests (no services, no API keys; LLM and embeddings replaced by fakes; also run by GitHub
Actions on every push):

```bash
uv run pytest
```

Integration tests, against the running Compose stack (`docker compose up -d --build` first). They
use separate `onboarding_test` / `onboarding_eval` databases, so the app's data is not touched.
The **pipeline replay tests** run every sample email end to end on recorded Claude and OpenAI
responses in `tests/recordings/` — no API key needed. The live tests skip when a key is missing:

```bash
uv run pytest -m integration
```

Replay uses the models the responses were recorded with (`tests/recordings/models.json`), whatever
your `.env` says. Re-record after changing a prompt, schema or model (needs both API keys):

```bash
uv run pytest -m integration tests/integration/test_pipeline_replay.py --record
```

After a change to one prompt, `--record-missing` replays the existing responses and calls the
API only for the calls that have no recording yet. It refuses a new call whose model in `.env`
differs from the pinned one in `models.json`:

```bash
uv run pytest -m integration tests/integration/test_pipeline_replay.py --record-missing
```

## Extraction accuracy

The accuracy report compares every extracted field with the answer key
(`sample_data/answers.yaml`) and breaks it down by field, document type, source format and
confidence; it also checks the High-confidence threshold. Latest live run:
[docs/accuracy-report.md](docs/accuracy-report.md).

```bash
uv run python -m onboarding.presentation.cli.eval accuracy                              # live (API keys)
uv run python -m onboarding.presentation.cli.eval accuracy --replay tests/recordings    # no keys, recorded responses
```

## Project layout

Four layers, dependencies pointing inwards (details in [architecture.md](docs/architecture.md#code-layers-t112t118)):

```
src/onboarding/
  domain/          entities, business rules by stage, interfaces — pure Python, no I/O
  application/     use cases, the verification agent and its tools, read-model contracts
  infrastructure/  adapters: database (repositories, unit of work, queries), LLM, readers, queue
  presentation/    entry points: web app, Celery tasks, intake watcher + Gmail poller, CLIs;
                   bootstrap.py wires adapters to use cases
alembic/           database migrations
config/            policy numbers, confidence penalties, gate keywords, document types (YAML)
tests/unit/        by layer, no services (in-memory fakes in tests/fakes/)
tests/integration/ real database, recorded-response replay, live stack
docs/              requirements, decisions, architecture and plans
```

| Part | Command |
|---|---|
| Web app | `uvicorn onboarding.presentation.web.main:app` |
| Worker | `celery -A onboarding.infrastructure.queue.celery_app worker` |
| Drop-folder intake | `python -m onboarding.presentation.intake.watcher` |
| Gmail intake | `python -m onboarding.presentation.intake.gmail_poller` |
| Load the knowledge base | `python -m onboarding.presentation.cli.kb load` |
| Accuracy report | `python -m onboarding.presentation.cli.eval accuracy [--record DIR \| --replay DIR]` |

Docker Compose runs all of these for you; the commands are for running a part on its own.

## Docs

- [Requirements](docs/requirements.md) · [Architecture](docs/architecture.md)
- [Technical decisions](docs/technical-decisions.md) ·
  [Business assumptions](docs/business-assumptions.md)
- [Master plan](docs/master-plan.md) · [M1 plan](docs/m1-plan.md)

## Credits

Icons from [Lucide](https://lucide.dev) (ISC licence), bundled in `src/onboarding/presentation/web/static/icons.svg`.
HTMX 1.9.12 (BSD 2-Clause) vendored in `src/onboarding/presentation/web/static/htmx.min.js`.
