# Supplier Onboarding Agent — Architecture

**Status:** Level 0 v2 (drop-folder intake, T27, T28) and Level 1 v2 approved Sat 28 Nov (D-P1e).
**Updated Sat 28 Nov (after M1):** Level 1 and the workflow now show the system **as built in M1**
(all 9 phases done). Level 0 is unchanged.
Related: [master-plan.md](master-plan.md) · [technical-decisions.md](technical-decisions.md)

---

## Level 0 — System context

The whole system is one box. This level shows **who and what it talks to**, and what flows
between them. It says nothing yet about what is inside the box.

```mermaid
flowchart LR
    supplier["👤 Supplier contact<br/>(sends onboarding pack)"]
    officer["👤 Procurement officer<br/>(reviews, chats, approves)"]
    manager["👤 Procurement manager<br/>(owns the policy)"]

    dev["👤 Developer / demo<br/>(copies .eml files)"]
    inbox[/"📂 Drop folder data/inbox/<br/>(.eml files — stands in for<br/>the mailbox, T27, T28)"/]

    system(["🏭 Supplier Onboarding Agent<br/>(Kestrel Components)"])

    llm["🧠 LLM provider<br/>(Anthropic — swappable)"]
    embed["🔢 Embedding provider<br/>(OpenAI, T91)"]
    trace["📈 Tracing<br/>(LangSmith)"]

    supplier -.->|"email + attachments<br/>(saved as an .eml file)"| inbox
    dev -- "drops .eml file" --> inbox
    inbox -- "new .eml file, read on arrival" --> system

    officer -- "review decisions, corrections, chat questions" --> system
    system -- "cases, queues, live pipeline, evidence, chat answers" --> officer

    manager -- "onboarding policy, supplier list" --> system
    system -- "audit trail of every case and decision" --> manager

    system -- "document text / images, prompts, tool results<br/>(IBANs redacted from text, T71, T72)" --> llm
    llm -- "extracted fields, findings, answers" --> system

    system -- "policy sections, supplier records, queries" --> embed
    embed -- "vectors" --> system

    system -- "traces of every LLM and agent run" --> trace
```

## Actors and external systems

| Element | Type | What it gives the system | What it gets from the system |
|---|---|---|---|
| **Supplier contact** | Person (outside the company) | Onboarding pack by email (PDF, scan, XLSX, CSV, PNG, JPG) | Nothing directly in the MVP — the officer replies by their own email (B21) |
| **Procurement officer** | Person (main user) | Approve / correct / reject decisions, chat questions | Cases, queues, live pipeline view, extracted data with evidence, cited findings, confidence, chat answers |
| **Procurement manager** | Person | The Supplier Onboarding Policy and the existing supplier list | Audit trail of every case and decision |
| **Drop folder** (`data/inbox/`) | Folder outside the system, mounted into it | Each supplier email as an `.eml` file (with its attachments); stands in for a mailbox in the MVP (T27, T28) | The file is moved to `processed/` or `failed/` after reading |
| **Developer / demo** | Person (MVP only) | Copies the sample `.eml` files into the drop folder | — |
| **LLM provider** | External service (Anthropic, swappable) | Classification, extraction, vision reading, verification reasoning, chat answers | Document text or images, prompts, tool results — IBANs redacted from text first (T71, T72); images / scans (R49b) and other personal data (R49c) not yet |
| **Embedding provider** | External service (OpenAI `text-embedding-3-small`, T91; was Voyage AI) | Vectors for policy sections, supplier records and queries | Text to embed — supplier records without bank details (D-P5c) |
| **Tracing** | External service (LangSmith) | Trace views for the developer and the demo | Every LLM call and agent run, with IBANs already replaced by placeholders (T72) |

## Boundaries and notes

- **Inside the box** (detailed at Level 1): web UI, intake, pipeline, agent and tools, database
  and vector store. All run locally with Docker Compose (T21).
- **Outside the box:** the people, the drop folder and the three cloud services.
- **Data leaving the company:** document content goes to the LLM and embedding providers, and
  traces go to LangSmith. Sensitive data (bank details, personal data) must not be sent to the
  LLM (T71, B42): in M1, IBANs in text are redacted by regex inside the LLM wrapper, which blocks
  any call still holding one; traces and embedding queries see only placeholders (T72, R49a).
  Known gaps until a later phase: images and scanned PDFs (R49b, TQ12) and other personal data
  such as emails, phones and names (R49c). Masking in logs stays M3 (R49).
- **Email intake is a drop folder** (T27, T28, resolves TQ1): there is no mailbox integration in
  the MVP. The supplier's email reaches the system as an `.eml` file in `data/inbox/`; in the demo
  the developer copies the sample files there (dotted line: the supplier never touches the
  folder). Reading and processing are separate code, so a real mailbox (e.g. IMAP) can replace
  the folder later without changing the rest.
- **Policy and supplier list** come from the procurement manager. In the MVP they are generated
  sample files loaded at start-up (T22).

---

## Level 1 — Containers (running parts)

**Status:** v3 — **as built in M1** (28 Nov). v2 (drop-folder intake, Celery + RabbitMQ, gate) was
approved Sat 28 Nov (D-P1e); v3 adds what M1 actually built: the knowledge-base loader as a
one-shot Compose service, the officer pages, the streamed case chat, the agent's two tools, and the
test / evaluation tooling that runs outside Compose (Phase 9).

A *container* here means a separately running part (a process or a Docker service), not a code
module. Level 1 shows what runs, what each part is responsible for, and how they talk.

### M1 (MVP, as built)

Follow the numbers: **① an email arrives → ② it is queued → ③ the worker processes it → ④ the
officer reviews it**. Everything in the top box runs locally in Docker Compose. Every part stores
its data in Postgres and the file volume; every Claude call has its IBANs redacted first. Details
of each part are in the responsibilities table below.

```mermaid
flowchart TB
    dev["👤 Developer<br/>drops .eml files"]
    officer["👤 Procurement officer<br/>(browser)"]

    subgraph compose["Docker Compose — runs locally"]
        direction LR
        inbox[/"📂 data/inbox/"/] --> intake["① intake<br/>reads each new email"]
        intake -- "new email" --> mq[["② rabbitmq<br/>task queue"]]
        mq --> worker["③ worker<br/>gate → read → extract →<br/>checks → agent → route"]
        app["④ app — officer UI<br/>queues · case page ·<br/>live view · chat"] -- "flagged email<br/>marked onboarding" --> mq
        kb["🌱 kb-load<br/>loads policy + suppliers<br/>once at start-up"]
    end

    subgraph store["Storage"]
        direction LR
        db[("🐘 Postgres + pgvector<br/>cases · decisions ·<br/>policy + supplier search")]
        files[("📁 File volume<br/>emails · attachments ·<br/>page images")]
    end

    subgraph cloud["Cloud services"]
        direction LR
        llm["🧠 Anthropic Claude<br/>reads, extracts, reasons"]
        emb["🔢 OpenAI<br/>embeddings"]
        ls["📈 LangSmith<br/>traces"]
    end

    dev --> inbox
    officer <--> app
    worker -- "read / write<br/>(intake, app, kb-load too)" --> store
    worker -- "🛡️ IBANs redacted first<br/>(the app's chat too)" --> cloud
```

**Testing and evaluation** (Phase 9) run outside Compose, on the developer machine and in CI:

```mermaid
flowchart LR
    dev["👤 Developer"]
    push["⬆️ git push"]
    eval["📊 Eval CLI<br/>accuracy report"]
    tests["🧪 pytest<br/>unit · replay · live"]
    ci["⚙️ GitHub Actions<br/>lint + unit tests"]
    rec[("🎞️ tests/recordings/<br/>saved Claude + OpenAI answers")]
    evaldb[("🐘 onboarding_eval")]
    testdb[("🐘 onboarding_test")]

    dev --> eval
    dev --> tests
    push --> ci
    eval --> evaldb
    tests --> testdb
    eval -- "record / replay" --> rec
    tests -- "replay, no API key" --> rec
```

### Later milestones (only the changes)

| Milestone | Change at Level 1 |
|---|---|
| M1.1 | Separate `gate` and `extraction` queues, each with its own worker count (T46) |
| M2 | `process_file` tasks per attachment + join (T39); outbox table + relay as a Celery beat task (T41, T47); local OCR inside the worker |
| M3 | Stale-work recovery job (T42) as a Celery beat task |
| Later (R49b, TQ12) | Redaction also covers images and scanned PDFs (e.g. local OCR finds sensitive values and blacks them out before vision); milestone to be chosen |

### Responsibilities

| Container | Responsibility | Milestone |
|---|---|---|
| **intake** (watcher) | Watches `data/inbox/`; parses each new `.eml`; skips a known Message-ID; saves the email row and the raw file; moves the file to `processed/` or `failed/`; sends `process_email` | M1 |
| **app** (FastAPI) | UI pages (queues dashboard, inbox with filters, live view with four-stage timeline, two-column case page with confidence ledger and agent panel, system page), officer actions (approve / correct / reject, mark flagged email), SSE live view, case chat | M1 |
| **RabbitMQ** | Durable task queue for Celery (`acks_late`) | M1 |
| **worker** (Celery) | `process_email`: gate (keyword rules, else LLM) → request + attachments. `process_request`: read → classify → group → extract → assemble → 8 checks → duplicate and bank-change detection in code → agent → confidence → routing. Every step written to the steps table | M1 |
| **Postgres + pgvector** | Single source of truth, plus vectors for policy sections and supplier records | M1 |
| **File volume** | Raw `.eml`, original attachments, rendered page images (for vision and evidence) | M1 |
| **kb-load** (one-shot Compose service) | At start-up: migrate, split the policy into sections, load the supplier list (stable ids, T104), embed both, store in pgvector | M1 |
| **Eval CLI + tests** (developer machine, not in Compose) | `python -m onboarding.presentation.cli.eval accuracy` runs every sample email through the real pipeline in-process into `<db>_eval` and writes the accuracy report; `pytest -m integration` runs replay tests on recorded responses (no API key) and live tests against the running stack; GitHub Actions runs lint + unit tests | M1 (Phase 9) |
| **Redaction** (code, not a container: `RedactingLLM` wraps the `LLM` interface) | Every text bound for the LLM — gate email body, page text, extraction input, agent tool results, chat context — has every IBAN-shaped string (valid checksum or not) replaced by `[IBAN_n]`; the map stays in memory for that call and code puts the real values back in the answer. A final check blocks the call if an IBAN-shaped string remains. Runs before the traced client call, so LangSmith sees placeholders; embedding queries use the same function (T71, T72, R49a). Gaps: images / scans (R49b), emails, phones, names (R49c) | M1 (IBANs in text) |

### Key flows

1. **Email arrives** → watcher saves the email and raw file → `process_email` → gate decides
   (onboarding / not onboarding / flagged) → for onboarding: request + attachments saved →
   `process_request`.
2. **Request runs** → each stage writes its result and a step record; the SSE endpoint polls the
   steps table and pushes new steps to open browsers.
3. **Officer reviews** → pages read from Postgres; approve / correct / reject recorded as a
   decision; approval adds the supplier to the supplier list (and its vector). Approval is
   blocked while a mandatory document is missing (B18); reject, correct and approving a
   High-risk case need a note (D-P7c); decisions are final (B20).
4. **Flagged email** → officer marks it onboarding → request created → `process_request`.
5. **Officer asks in chat** → the chat endpoint runs the agent with the same tools and streams
   the answer with citations.
6. **Any LLM call** → goes through the `RedactingLLM` wrapper (T71, T72); IBANs never leave as
   plain text, and a call that still holds one is blocked. Images and scanned pages are the M1 gap (R49b).
7. **Accuracy run / replay tests** (developer) → the eval CLI or pytest runs the same pipeline
   in-process; `RecordingLLM` / `RecordingEmbedder` sit below `RedactingLLM` and record or replay
   each response, keyed by a hash of the call, with the models pinned in
   `tests/recordings/models.json` (T104, T108).

### Open architecture questions

| ID | Question | Options |
|---|---|---|
| AQ1 | ~~Step events → SSE~~ | Resolved by T48: SSE endpoint polls the pipeline-steps table about every second |
| AQ2 | ~~Attachment storage~~ | Resolved by T49: local Docker volume behind a storage interface |
| AQ3 | ~~Where chat runs~~ | Resolved by T50: in the app, streamed |

**Note:** the old diagrams 1a and 1b were replaced by v2 (28 Nov) and v3 above (as built).

---

## Workflow (end to end)

**Status:** **As built in M1** (updated Sat 28 Nov). No open questions remain. Boxes marked
"M2" / "M3" are later milestones, not built.

```mermaid
flowchart TD
    A["📂 .eml file dropped in data/inbox/"] --> B["Reader<br/>parse sender, to, subject, date, body, Message-ID"]
    B --> C{"Message-ID<br/>already stored?"}
    C -- yes --> C1["Skip · move file to processed/"]
    C -- no --> D["Save email row (status: received)<br/>+ raw .eml in file storage<br/>move file to processed/"]
    D --> E[["MVP: send process_email(email_id) to RabbitMQ right after commit (T44)<br/>M2: outbox row in the same transaction → relay (T41)"]]

    E --> F["Gate consumer (Celery worker)<br/>load email from DB"]
    F --> G{"Onboarding request?<br/>rules first, LLM only if unclear<br/>(email body redacted first, T71)"}
    G -- no --> G1["Email status: not onboarding<br/>+ reason (B31)"]
    G -- unsure --> G2["Email status: flagged + reason (B32)<br/>stops here until the officer decides"]
    G2 -- "officer: onboarding<br/>(creates request, then start_request)" --> H
    G2 -- "officer: not onboarding + note" --> G1
    G -- yes --> H["Create onboarding request (status: pending)"]
    H --> I["Store attachments in file storage<br/>skip inline images · detect real file type<br/>hash + size → attachment rows"]
    I --> J[["start_request(request_id) → process_request (T38)<br/>MVP: sent right after commit (T44) · M2: outbox (T41)<br/>one queue in the MVP (T46)"]]

    J --> K["process_request (Celery worker)<br/>load request · status: pending → processing (atomic)<br/>MVP: files processed concurrently inside this task (T43)<br/>M2: one process_file task per attachment + join (T39)"]
    K --> L["For each file: read the attachment into pages (code)<br/>all readers output Markdown (T33)<br/>text PDF → pymupdf4llm · XLSX → openpyxl · CSV → csv<br/>PNG / JPG / scanned page → image for LLM vision<br/>other → unsupported"]
    L --> L2["🛡️ From here on every LLM call goes through the RedactingLLM wrapper (T71, T72)<br/>IBANs in text → [IBAN_n], blocked if one remains<br/>images / scanned pages: not redacted in M1 (R49b, TQ12)"]
    L2 --> M["Classify each page (separate LLM call, T34)<br/>registration · insurance · bank letter · unknown<br/>+ confidence + reason"]
    M --> M2["Group neighbouring same-type pages into documents (T35)<br/>merged PDF → several documents"]
    M2 --> N["Per document: extract with that type's schema<br/>value + confidence + source quote<br/>validate → retry failed fields once → normalise<br/>[IBAN_n] in values and quotes swapped back to real IBANs in code before validation (T72)"]
    N --> N1["When all files are done (MVP: inside the task · M2: join, T39)<br/>Assemble request (code)<br/>fill slots: registration · insurance · bank letter<br/>missing slot → finding · two of a type → flag (B33)<br/>no registration → category unknown, checks skipped (B34)<br/>unknown docs listed · split documents not merged (T36)"]
    N1 --> O["8 checks in code (Policy §3, §4)<br/>mandatory documents · IBAN checksum · insurance validity<br/>minimum cover · account holder match · form IBAN match<br/>insured name match · bank letter format (T97)<br/>pass / fail / skipped"]
    O --> O2["Duplicate supplier and bank-change detection in code<br/>registration no. · VAT · fuzzy name vs supplier list (T85)<br/>IBAN differs from the record → bank change"]
    O2 --> P["Verification agent (LangGraph)<br/>tools: search_policy, lookup_supplier (hybrid search, T80)<br/>tool results redacted before the LLM (T71)<br/>adds findings only; each must carry a valid citation,<br/>otherwise it is dropped"]
    P --> Q["Confidence score in code (T88)<br/>100 − penalties: lowest critical-field confidence,<br/>failed / skipped checks, findings by severity<br/>High ≥ 90 (B26a, checked on the test set)"]
    Q --> R{"Routing rules in code"}
    R -- "1st: bank change · possible duplicate<br/>(whatever the agent says)" --> R1["🔴 High risk"]
    R -- "else: low confidence, failed check<br/>or high / medium finding" --> R2["🟠 Needs attention"]
    R -- "High confidence, no high / medium findings (D-P6i)" --> R3["🟢 Fast-track<br/>Verified – awaiting sign-off"]

    R1 --> S["👤 Officer reviews case page<br/>evidence · findings · chat"]
    R2 --> S
    R3 --> S
    S -- "approve<br/>(blocked if a mandatory document is missing, B18;<br/>High risk needs a note)" --> T["Supplier added to supplier list<br/>(and its search chunk)"]
    S -- "correct (note required)" --> N2["Fixed value saved, original kept (B35)<br/>MVP: nothing re-runs · M3: re-run checks + agent"]
    S -- "reject (note required)" --> U["Request closed<br/>supplier must resubmit everything as a new request"]
    S -- "ask in chat" --> V["Case chat: streamed answer<br/>citations [[policy:§x]] [[supplier:id]] [[document:file]]<br/>checked in code; unverified ones removed"]
```

Every step writes its result to the database and emits a step event for the live pipeline
view (SSE). Every LLM call and agent run is traced in LangSmith. Every text sent to the LLM is
redacted first (T71, R49a); images and scanned pages are not redacted in M1 (R49b, TQ12).

### Statuses

| Object | Statuses |
|---|---|
| **Email** | received → onboarding · not onboarding · flagged · failed |
| **Onboarding request** | pending → processing → Fast-track · Needs attention · High risk → approved · rejected (· failed) |
| **Attachment** | stored → extracting → extracted · unsupported · failed |

### Open workflow questions

Settled: G1 → B31 · G2, G2a → B32 · Q3 → T29 · Q4 → T30 (Celery workers) + T31 (RabbitMQ broker) · separate request task → T38 · Q5 → T43 in the MVP (one task per request, files concurrent), T39 in M2 (task per file + join) · TQ7 → T44 in the MVP (send after commit, gap accepted), T41 in M2 (outbox) + T42 (stale-work recovery, M3) · TQ8 → M1.1 scope in master plan · TQ9 → T46 (one queue in the MVP) · TQ10 → T47, T42 · Q6 → B35 (save only in the MVP; re-run in M3) · join rule → T45 (unsupported/failed file counts as done).

No open workflow questions remain.

## Code layers (T112–T118)

**Updated Sat 28 Nov** after the clean-architecture refactor
([plan](phases/refactor-clean-architecture.md)); replaces T55.

```
src/onboarding/
  domain/                 1. pure Python, no I/O
    entities/             case objects as dataclasses (email, request, document, verification, …)
    rules/<stage>/        business rules: intake · extraction · verification (checks, duplicates,
                          bank change, confidence, routing) · review
    interfaces/           contracts the outer layers implement: repositories, unit of work, LLM,
                          embedder, storage, readers, dispatcher, mailbox
    exceptions.py         errors an adapter raises and a use case catches
  application/            2. use cases — orchestrate domain rules through the interfaces
    use_cases/            intake, gate, create request, process request (+ stages/), review,
                          flagged email, chat, load knowledge base
    agent/                LangGraph tool loop, tool registry (one module per tool), prompts
    queries/              read-model contracts (pages, KB search) and the hybrid search
    evaluation/           accuracy method and in-process runner
  infrastructure/         3. adapters
    database/             connection, ORM models, mappers, repositories, unit of work, queries/
    llm/                  Anthropic client, RedactingLLM, recording, OpenAI embedder
    readers/ queue/ storage.py mailbox/ config.py health.py evaluation_setup.py …
  presentation/           4. every way in
    bootstrap.py          composition root: the only module that builds adapters
    web/                  FastAPI app, routes, view helpers, templates, static
    worker/ intake/ cli/  Celery tasks · drop-folder watcher + Gmail poller · kb / eval commands
alembic/                  migrations
```

Dependencies point inwards: **presentation → application → domain**, and infrastructure
implements the interfaces in `domain/interfaces/` (and the read-model contracts in
`application/queries/`). `domain/` imports nothing outside itself; `application/` imports only
`domain/`; only `presentation/bootstrap.py` builds adapters — all enforced by
`tests/unit/test_architecture.py`. A use case opens its own unit of work and commits it (T114);
repositories return entities and save only on `update()` (T113); pages read through queries (T115).

## Next levels

- **Level 2 — Components:** modules inside the pipeline (readers, extractor, checks, agent,
  tool registry, confidence, routing), stage contracts, extension points for M1.1 / M2 / M3.
- **Data model:** case, document, field, finding, decision, supplier, pipeline step.
