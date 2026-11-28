# Supplier Onboarding Agent — Architecture

**Status:** Level 0 v2 (drop-folder intake, T27, T28) and Level 1 v2 approved Sat 28 Nov (D-P1e).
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

**Status:** DRAFT v2 — redrawn for the drop-folder intake (T27, T28), Celery + RabbitMQ in the
MVP (T30, T31, T43, T44, T46) and the gate. Approved Sat 28 Nov (D-P1e).

A *container* here means a separately running part (a process or a Docker service), not a code
module. Level 1 shows what runs, what each part is responsible for, and how they talk.

### M1 (MVP)

```mermaid
flowchart LR
    officer["👤 Procurement officer<br/>(browser)"]
    dev["👤 Developer / demo<br/>copies .eml files"]

    subgraph compose["Docker Compose (local)"]
        direction LR
        inbox[/"📂 data/inbox/<br/>(mounted folder)"/]
        watcher["👀 Intake watcher<br/>(own Compose service, T64)"]
        subgraph app["🐍 App container (FastAPI)"]
            direction TB
            web["Web UI<br/>Jinja + HTMX pages<br/>+ officer actions"]
            sse["Live updates<br/>SSE (polls steps table, T48)"]
            chat["Case chat<br/>(streamed, T50)"]
        end
        mq[["🐇 RabbitMQ<br/>one queue (T46)"]]
        worker["⚙️ Celery worker(s)<br/>process_email · process_request"]
        db[("🐘 Postgres + pgvector<br/>emails, requests, attachments,<br/>pages, documents, fields, checks,<br/>findings, steps, decisions,<br/>suppliers · vectors")]
        files[("📁 File volume (T49)<br/>raw .eml + attachments<br/>+ rendered page images")]
        seed["🌱 Knowledge-base loader<br/>(one-off command)"]
        redact{{"🛡️ RedactingLLM wrapper (T71, T72)<br/>IBANs in text → [IBAN_n] placeholders<br/>map kept in memory · blocks call if one remains"}}
    end

    llm["🧠 LLM provider<br/>(Anthropic)"]
    embed["🔢 OpenAI embeddings"]
    trace["📈 LangSmith"]

    dev --> inbox
    watcher -- "reads new .eml" --> inbox
    watcher -- "email row" --> db
    watcher -- "raw .eml" --> files
    watcher -- "process_email(email_id)" --> mq

    mq --> worker
    worker -- "process_request(request_id)" --> mq
    worker -- "rows + step records" --> db
    worker -- "attachments, page images" --> files
    worker --> redact
    redact -- "redacted text,<br/>images (not redacted in M1, R49b)" --> llm
    worker -- "queries (IBANs redacted, T72)" --> embed
    worker -. traces .-> trace

    officer -- "pages, approve / correct / reject,<br/>mark flagged email" --> web
    officer -- "live pipeline view" --> sse
    officer -- "questions" --> chat
    web -- "read / write" --> db
    web -- "mark onboarding →<br/>process_request" --> mq
    sse -- "poll steps" --> db
    chat --> redact
    chat -- "policy + supplier search" --> db
    chat -. traces .-> trace

    seed -- "policy sections + supplier records,<br/>embedded" --> db
    seed --> embed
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
| **Intake watcher** | Watches `data/inbox/`; parses each new `.eml`; skips a known Message-ID; saves the email row and the raw file; moves the file to `processed/` or `failed/`; sends `process_email` | M1 |
| **App (FastAPI)** | UI pages, officer actions (approve / correct / reject, mark flagged email), SSE live view, case chat | M1 |
| **RabbitMQ** | Durable task queue for Celery (`acks_late`) | M1 |
| **Celery worker(s)** | `process_email`: gate → request + attachments. `process_request`: read → classify → group → extract → assemble → checks → agent → confidence → routing. Every step written to the steps table | M1 |
| **Postgres + pgvector** | Single source of truth, plus vectors for policy sections and supplier records | M1 |
| **File volume** | Raw `.eml`, original attachments, rendered page images (for vision and evidence) | M1 |
| **Knowledge-base loader** | One-off command: split the policy into sections, load the supplier list, embed both, store in pgvector | M1 |
| **Redaction** (code, not a container: `RedactingLLM` wraps the `LLM` interface) | Every text bound for the LLM — gate email body, page text, extraction input, agent tool results, chat context — has every IBAN-shaped string (valid checksum or not) replaced by `[IBAN_n]`; the map stays in memory for that call and code puts the real values back in the answer. A final check blocks the call if an IBAN-shaped string remains. Runs before the traced client call, so LangSmith sees placeholders; embedding queries use the same function (T71, T72, R49a). Gaps: images / scans (R49b), emails, phones, names (R49c) | M1 (IBANs in text) |

### Key flows

1. **Email arrives** → watcher saves the email and raw file → `process_email` → gate decides
   (onboarding / not onboarding / flagged) → for onboarding: request + attachments saved →
   `process_request`.
2. **Request runs** → each stage writes its result and a step record; the SSE endpoint polls the
   steps table and pushes new steps to open browsers.
3. **Officer reviews** → pages read from Postgres; approve / correct / reject recorded as a
   decision; approval adds the supplier to the supplier list (and its vector).
4. **Flagged email** → officer marks it onboarding → request created → `process_request`.
5. **Officer asks in chat** → the chat endpoint runs the agent with the same tools and streams
   the answer with citations.
6. **Any LLM call** → goes through the `RedactingLLM` wrapper (T71, T72); IBANs never leave as
   plain text, and a call that still holds one is blocked. Images and scanned pages are the M1 gap (R49b).

### Open architecture questions

| ID | Question | Options |
|---|---|---|
| AQ1 | ~~Step events → SSE~~ | Resolved by T48: SSE endpoint polls the pipeline-steps table about every second |
| AQ2 | ~~Attachment storage~~ | Resolved by T49: local Docker volume behind a storage interface |
| AQ3 | ~~Where chat runs~~ | Resolved by T50: in the app, streamed |

**Note:** diagrams 1a and 1b above predate the drop-folder intake (T27, T28), Celery + RabbitMQ in the MVP (T30, T31) and the gate. They are to be redrawn.

---

## Workflow (end to end)

**Status:** DRAFT. Items marked ❓ are still open (see the list at the end of this section).
Level 1 diagrams above will be redrawn once the ❓ items are settled.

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
    I --> J[["start_request(request_id) → process_request (T38)<br/>MVP: sent right after commit (T44) · M2: outbox (T41)<br/>queue layout ❓TQ9"]]

    J --> K["process_request (Celery worker)<br/>load request · status: pending → processing (atomic)<br/>MVP: files processed concurrently inside this task (T43)<br/>M2: one process_file task per attachment + join (T39)"]
    K --> L["For each file: read the attachment into pages (code)<br/>all readers output Markdown (T33)<br/>text PDF → pymupdf4llm · XLSX → openpyxl · CSV → csv<br/>PNG / JPG / scanned page → image for LLM vision<br/>other → unsupported"]
    L --> L2["🛡️ From here on every LLM call goes through the RedactingLLM wrapper (T71, T72)<br/>IBANs in text → [IBAN_n], blocked if one remains<br/>images / scanned pages: not redacted in M1 (R49b, TQ12)"]
    L2 --> M["Classify each page (separate LLM call, T34)<br/>registration · insurance · bank letter · unknown<br/>+ confidence + reason"]
    M --> M2["Group neighbouring same-type pages into documents (T35)<br/>merged PDF → several documents"]
    M2 --> N["Per document: extract with that type's schema<br/>value + confidence + source quote<br/>validate → retry failed fields once → normalise<br/>[IBAN_n] in values and quotes swapped back to real IBANs in code before validation (T72)"]
    N --> N1["When all files are done (MVP: inside the task · M2: join, T39)<br/>Assemble request (code)<br/>fill slots: registration · insurance · bank letter<br/>missing slot → finding · two of a type → flag (B33)<br/>no registration → category unknown, checks skipped (B34)<br/>unknown docs listed · split documents not merged (T36)"]
    N1 --> O["Checks in code<br/>mandatory docs · IBAN · expiry · cross-document match"]
    O --> P["Verification agent (LangGraph)<br/>tools: policy search, supplier lookup<br/>tool results redacted before the LLM (T71)<br/>bank-detail comparison stays in code<br/>cited findings + risk category"]
    P --> Q["Confidence score in code (High ≥ 90)"]
    Q --> R{"Routing rules in code"}
    R -- "bank change · possible duplicate" --> R1["🔴 High risk"]
    R -- "Low confidence or findings" --> R2["🟠 Needs attention"]
    R -- "High confidence, no high / medium findings (D-P6i)" --> R3["🟢 Fast-track<br/>Verified – awaiting sign-off"]

    R1 --> S["👤 Officer reviews case page<br/>evidence · findings · chat"]
    R2 --> S
    R3 --> S
    S -- approve --> T["Supplier added to supplier list"]
    S -- correct --> N2["Fixed value saved, original kept (B35)<br/>MVP: nothing re-runs · M3: re-run checks + agent"]
    S -- reject --> U["Request closed<br/>supplier must resubmit everything as a new request"]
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

## Code layers (T55)

```
src/onboarding/
  domain/          enums, value objects, business rules — pure Python, no I/O
  application/     use cases: intake, gate, process_request, review, chat
  infrastructure/  config, database (ORM models, sessions), LLM, embeddings, storage, readers
  web/             FastAPI routes + templates (thin)
  worker/          Celery tasks (thin: call application)
```

Dependencies point inwards: `web/` and `worker/` → `application/` → `domain/` (+ `infrastructure/`).
`domain/` imports nothing from the other layers or from database, LLM, broker or web libraries —
enforced by `tests/test_architecture.py`.

## Next levels

- **Level 2 — Components:** modules inside the pipeline (readers, extractor, checks, agent,
  tool registry, confidence, routing), stage contracts, extension points for M1.1 / M2 / M3.
- **Data model:** case, document, field, finding, decision, supplier, pipeline step.
