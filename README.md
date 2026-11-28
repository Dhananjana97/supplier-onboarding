# Supplier Onboarding Agent

An agent that turns a supplier's onboarding email (with its attachments) into a checked,
scored and routed onboarding request for an officer to sign off.

> **Status:** M1 (MVP) complete — all 9 phases built: email intake with the onboarding gate,
> reading / classifying / extracting every attachment (IBANs redacted before any Claude call), the
> knowledge base and eight policy checks, duplicate and bank-change detection, a LangGraph
> verification agent with tools, confidence in code and routing to Fast-track / Needs attention /
> High risk, and officer review (approve / correct / reject with a decision log) plus a streamed
> case chat with checked citations, in a calm "Ledger" UI: queues dashboard, live timeline,
> two-column case page with an agent + RAG panel, and a system page showing queues and workers.
> Phase 9 added a per-field accuracy report (108/108 fields on the sample set), replay tests on
> recorded responses (no API key) and CI. Not built yet: the "extend with one tool" demo and the
> later milestones (M1.1, M2, M3) — see [Roadmap](#roadmap) and
> [How to add a tool](#how-to-add-a-tool-to-the-agent).
> Plans: [docs/master-plan.md](docs/master-plan.md) · [docs/m1-plan.md](docs/m1-plan.md) ·
> architecture: [docs/architecture.md](docs/architecture.md).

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

## Key decisions and trade-offs

Every decision is logged with the options considered and the reason:
[technical decisions](docs/technical-decisions.md) (T-numbers) and
[business assumptions](docs/business-assumptions.md) (B-numbers). The main ones:

| Decision | Trade-off accepted |
|---|---|
| **A human approves every supplier** (T26). High confidence only routes a case to Fast-track | Slower than auto-approval; but a wrong onboarding with bank details is the costliest failure (B17) |
| **Routing and confidence in code**, not in the prompt (T13, T88, T89). Bank change or possible duplicate is always High risk, whatever the agent says | Rules are fixed, not learnt; but a prompt can be ignored and code cannot. Every penalty is shown to the officer |
| **Agent only for verification and chat** (T12); extraction is one structured call per document with validate-and-retry (T11) | Less "agentic" than a full extraction agent; cheaper, faster and easier to test |
| **Field confidence = model self-report, lowered by code** when the source quote isn't in the page or validation fails after the retry (T76) | Self-reported confidence alone is unreliable; the code caps catch guessed values |
| **Hybrid search** (vector + full-text, reciprocal rank fusion) (T80) | More SQL than pure vector search; but registration and VAT numbers need exact matching |
| **IBANs redacted before every LLM call**; a call that still holds one is blocked (T71, T72) | Only IBANs in text are covered in M1 (see limitations) |
| **Celery + RabbitMQ from the MVP** (T30, T31); database row first, then a queue message (T29) | More moving parts than in-process tasks; but work survives a restart and scales by adding workers |
| **Send the queue message right after commit** in the MVP (T44) | A crash between commit and send can leave a request pending; the outbox (T41) fixes this in M2 |
| **Provider and model set by config**: Haiku for gate and classification, Sonnet for extraction and vision, Opus for agent and chat (T3, T53) | Cost spread by task difficulty; any change means re-recording the replay tests (T108) |
| **Drop folder for email, plus Gmail over IMAP** (T28, T110) | No public webhook; but the demo needs no domain or public URL, and both sources share one code path |
| **Replay tests on recorded responses** (T20, T104) | A prompt or model change needs a re-record; in return tests are free, fast and repeatable |

## Limitations

- **Sensitive data in images and scans:** only IBANs in *text* are redacted. Bank details in a
  photo or scanned PDF still reach LLM vision (R49b). Email addresses, phone numbers and names in
  text are not redacted yet (R49c).
- **A correction does not re-run anything:** after an officer corrects a field, checks,
  confidence and queue stay as they were (B35). The officer still decides.
- **One task per request:** files are read in parallel threads inside one task, not as separate
  tasks, and there is one shared queue (T43, T46).
- **Commit-then-send gap** (T44) and **no stale-work recovery** after a worker crash (T42).
- **No size limits or streaming** for large files; at most 10 pages per extraction call, extra
  pages are flagged (T74).
- **No supplier reply:** the system does not draft the "missing information" email (B21).
- **No login:** fine for a local demo; the decision log still records who decided (B41).
- **Small sample set:** the 108/108 accuracy is on 5 generated onboarding cases, not real
  supplier packs. It shows the method and catches regressions; it is too small to calibrate the
  confidence threshold with certainty.
- **Live chat test:** `test_review_chat_e2e` failed in the last full integration run (the answer
  cited neither the expected policy section nor the supplier record); not yet diagnosed.

## Roadmap

| Milestone | What it adds |
|---|---|
| **Tool demo** | One new agent tool, added as described [below](#how-to-add-a-tool-to-the-agent) |
| **M1.1 Scale-out** | Separate `gate` and `extraction` queues with their own worker counts (T46); burst test |
| **M2 Hybrid OCR + fan-out** | Local OCR next to LLM vision, disagreement on critical values lowers confidence (T10); one task per file + join (T39); transactional outbox (T41) |
| **M3 Robustness** | Subprocess extraction with a kill-on-timeout (T17); streamed large files with size limits (T18); retries with model fallback; stale-work recovery (T42); re-run after a correction; masking in logs; token and cost per case |
| **Later** | Redaction for images and scans and for other personal data (R49b, R49c); drafted email to the supplier; more file types (DOCX) and document types |

## How to add a tool to the agent

The agent gets its tools from a registry
(`src/onboarding/application/agent/tools/__init__.py`, T14). Every module in that package that
exports a `TOOL` is picked up by `all_tools()`, and both the verification agent and the case chat
use it. The LangGraph loop itself (`agent/graph.py`) does not change.

1. **Add one module**, e.g. `src/onboarding/application/agent/tools/check_vat.py`:

   ```python
   from pydantic import BaseModel, Field

   from onboarding.application.agent.tools import Tool, ToolContext


   class CheckVatInput(BaseModel):
       vat_number: str = Field(description="EU VAT number, with country prefix, e.g. NL123456789B01")


   def run(context: ToolContext, args: CheckVatInput) -> dict:
       ...  # call the service, return plain JSON-able data (no bank details)


   TOOL = Tool(
       name="check_vat",
       description="Check whether an EU VAT number is valid and registered to the company.",
       input_model=CheckVatInput,
       run=run,
   )
   ```

   The input model becomes the tool's JSON schema. A tool that raises an error does not stop the
   agent: the error goes back to the model as the tool result.
2. **Tell the model about it:** add one line to the tool list in
   `agent/prompts/agent.txt` (verification) and `agent/prompts/chat.txt` (chat).
3. **If the tool needs something new** (an HTTP client, an API key), add it to `ToolContext` and
   build it in `presentation/bootstrap.py`. Today a tool gets the unit of work, the embedder and
   the knowledge search.
4. **If findings should cite the tool's result**, add a citation kind (`CitationKind`) and its
   check in `use_cases/stages/verify_request.py` (and the chat's marker check). Otherwise the
   tool can inform the agent, but its findings must cite an existing source.
5. **Test it:** update the registry test in `tests/unit/application/test_agent_tools.py`, add a
   unit test for `run`, and re-record the replay tests (the agent's tool list is part of each
   recorded call).

Tool inputs and results go through the same IBAN redaction as every other LLM call.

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
