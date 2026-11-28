# M1 · Phase 6 — Verification agent, confidence and routing

**Status:** ✅ Complete — signed off Sat 28 Nov 2026. Plan approved Sat 28 Nov 2026 —
decisions D-P6a–j and proposals P1–P6. Tasks 1–10 done; exit test passes.
Part of [m1-plan.md](../m1-plan.md). Decisions: [technical-decisions.md](../technical-decisions.md) ·
[business-assumptions.md](../business-assumptions.md) · flow: [architecture.md](../architecture.md).

## Goal

After the checks, `process_request` finishes the pipeline: **duplicate-supplier and bank-change
detection** against the supplier table, a **LangGraph verification agent** that uses registered
tools to review the case against the policy and the supplier list and returns cited findings with
a risk category, a **confidence score calculated in code** with its reasons, and **routing rules
in code** that put the request in Fast-track, Needs attention or High risk. The model can add
findings but can never move a case out of High risk or into Fast-track on its own (T13, R36).

Out of scope: full case page, review actions and chat (Phase 7); threshold calibration on the
test set (Phase 9, B26a); "extend with one tool" demo (R33 / TQ2, before recording).

**Privacy (T71, T72, B42):** every agent LLM call goes through the `RedactingLLM` wrapper,
including tool results, so the agent never sees an IBAN in text. Bank-detail comparison is
therefore done in code, not by the agent (D-P6c). Supplier search results carry no IBAN or
account holder (D-P5c).

## Acceptance criteria

Phase 6 is complete when every box is ticked.

**Exit test**
- [x] Cases 1–3 land in Fast-track, Needs attention and High risk; cases 5 and 6 land as the Phase 2 table expects (5 → Needs attention, 6 → Needs attention since 28 Nov, B43; was Fast-track)
- [x] Every agent finding has a citation (policy section, supplier record or document) and a risk category; a finding without a valid citation is handled per D-P6e
- [x] Case 3: possible duplicate supplier and bank-detail change are both found
- [x] Confidence score and its reasons are saved on each request; High ≥ 90
- [x] Unit tests show the model cannot override the routing rules
- [x] No IBAN reaches the agent's LLM calls or its LangSmith trace (placeholders only)
- [x] Each request has a LangSmith trace of the agent run, linked from the request
- [x] `uv run pytest` and `uv run pytest -m integration` are green

**Sign-off**
- [x] Decisions made in this phase logged (T85–T90, T91 embeddings switch, B43; D-P6a/b resolved)
- [x] Demo shown and approved (Sat 28 Nov, case 3 in Chrome)
- [x] Committed and pushed; phase marked ✅ in [m1-plan.md](../m1-plan.md)

## Facts from the sample data (checked 28 Nov)

Case 3 (Van der Molen Logistiek B.V.) vs the supplier list: **same registration number
(60318274) and VAT number (NL853920176B01)** as *Vandermolen Logistics B.V.*, a different name,
and a **different IBAN** (NL52 GRBK… vs NL47 GRBK…). Cases 1, 2, 5, 6 are not in the list.

## Decisions settled for this phase (Sat 28 Nov)

Each row's last column records the user's choice. Logged as decision-log rows in task 10.

| ID | Question | Options | Decision |
|---|---|---|---|
| D-P6a | Confidence formula (from m1-plan) | **A** start at 100 and subtract penalties, each penalty = one reason shown to the officer (table in P3) · **B** weighted average of signal scores (field confidence, checks, findings, file quality) | **Decided 28 Nov: A (100 minus penalties)** |
| D-P6b | Duplicate-supplier matching (from m1-plan) | **A** code: exact registration number, VAT number or IBAN match in the `supplier` table, or normalised name equal (D-P5h) → *possible duplicate*; plus the agent searches near names with `lookup_supplier` (hybrid) and may raise a *possible duplicate* finding citing the record · **B** code only (no agent part) · **C** embedding similarity only | **Decided 28 Nov: A (code + agent)** |
| D-P6c | Bank-detail change detection | **A** code only: request matched to an existing supplier (D-P6b, code part) **and** extracted IBAN ≠ that supplier's IBAN → *bank-detail change* finding (Financial & fraud, high, cites the supplier record + §4.3) · **B** the agent compares | **Decided 28 Nov: A (code only)** |
| D-P6d | What the agent is given and asked | **A** a case summary built in code (extracted fields, check results, existing findings, matched suppliers) + tools `search_policy`, `lookup_supplier`; asked to find policy issues the checks don't cover and near-name duplicates, returning structured findings · **B** also give it the page text of every document | **Decided 28 Nov: A (summary + 2 tools)** |
| D-P6e | Agent finding whose citation is invalid (policy ref not in the KB, supplier id not in the table, document not in the case) | **A** dropped, and listed in the step detail as "dropped: no valid citation" · **B** kept as a Data quality finding, low | **Decided 28 Nov: A (drop + log in step detail)** |
| D-P6f | How the agent calls the LLM, given T72 requires the `RedactingLLM` wrapper and our `LLM` interface has no tool calling yet | **A** add a `tools(...)` method to the `LLM` interface (Anthropic tool use), redacted in `RedactingLLM` like `text` / `structured` (tool results included); a **small hand-written LangGraph `StateGraph`** (model node → tool node → loop, max turns) calls it · **B** LangChain `ChatAnthropic` + LangGraph prebuilt ReAct agent, with redaction added as a pre-model hook · **C** a LangChain chat-model adapter that delegates to our `RedactingLLM`, used by the prebuilt agent | **Decided 28 Nov: A (`tools()` on our interface + own StateGraph)** |
| D-P6g | Agent limits | **A** max 6 model turns, Opus (T53), one final structured answer; over the limit → treat as agent failure (D-P6h) · **B** no turn limit | **Decided 28 Nov: A (max 6 turns)** |
| D-P6h | Agent fails (LLM error, refusal, turn limit, blocked by redaction) | **A** request goes on without agent findings, a *"verification agent did not finish"* finding (Data quality, high) is added, so routing sends it to Needs attention · **B** request status *failed* | **Decided 28 Nov: A (continue + finding)** |
| D-P6i | Which findings block Fast-track | **A** any finding of severity high or medium, any failed check, or Low confidence → Needs attention; *low* findings are shown but don't block on their own (they still cost confidence) · **B** any finding of any severity blocks Fast-track (architecture diagram wording) | **Decided 28 Nov: A (high / medium block)** — architecture diagram wording ("no findings") updated in task 10 |
| D-P6j | LangSmith trace scope and link | **A** the whole `process_request` is one root trace (classification, extraction and agent nested), its URL saved in `langsmith_trace_url` · **B** only the agent run is traced as its own root | **Decided 28 Nov: A (whole request)** — build note: Phase 4 runs files in a thread pool (D-P4j); the trace context must be copied into each thread (`contextvars.copy_context`) or those calls appear as separate roots |

## Proposals in this plan — approved 28 Nov (✅)

| # | Proposal | Alternative |
|---|---|---|
| P1 ✅ | **Tool registry** (T14): `application/tools/` — one module per tool exporting `TOOL = Tool(name, description, input_model, run)`; the registry imports every module in the package; the agent gets `registry.all()` | Tools listed by hand in the agent |
| P2 ✅ | Tool outputs carry their citation: `search_policy` → `{ref: "§4.2", title, text}`, `lookup_supplier` → `{supplier_id, name, registration_number, vat_number, country, category, status}` (no IBAN / account holder) | Free text |
| P3 ✅ | Penalty table (if D-P6a = A), all values in `config/confidence.yaml`: lowest critical-field confidence below 0.9 → −(0.9 − c) × 100 · each critical field missing → −15 · page classification confidence below 0.8 → −10 per document · each failed / unsupported file → −10 · each failed check → −15 · each skipped check → −5 · each finding: high −20, medium −10, low −5 · agent did not finish → −30 · floor 0; **High ≥ 90** (B26a) | Values in code |
| P4 ✅ | Routing as a pure function `route(signals) → queue + reasons`, rules in order: (1) bank-detail change or possible duplicate → **High risk** (R36, whatever the agent says); (2) per D-P6i → **Needs attention**; (3) else **Fast-track**. The agent's output is only an input of findings — there is no "queue" field it can set | — |
| P5 ✅ | Live-view steps: `duplicate_check`, `bank_change_check`, `agent` (detail: tool calls with arguments **and results — each retrieved policy ref / supplier id, title and score**, amended 28 Nov for the Phase 8 agent + RAG panel; findings kept / dropped), `confidence` (score + reasons), `routing` (queue + reasons) | One step `verification` |
| P6 ✅ | Dependencies: `langgraph` (T4) added to main | — |

### Expected outcome per sample case

| Case | Expected queue | Why |
|---|---|---|
| 1 Lumen | Fast-track | no findings, all checks pass, high field confidence |
| 2 Brightside | Needs attention | missing bank letter, cover below minimum |
| 3 Van der Molen | High risk | possible duplicate (same reg / VAT number) + bank-detail change |
| 5 Hollandia | Needs attention | two "file could not be read" findings (assembly) |
| 6 Scheldt Steel | ~~Fast-track~~ **Needs attention** (B43) | two documents from the merged PDF, all checks pass; the agent flags the bank-portal CSV export as not a bank letter (§3) |

## Layout

```
src/onboarding/
  domain/
    duplicates.py            # exact ID / normalised-name match → matches (D-P6b code part)
    bank_change.py           # matched supplier IBAN vs extracted IBAN (D-P6c)
    confidence.py            # penalties → score, level, reasons (D-P6a, P3)
    routing.py               # route(signals) → queue + reasons (P4)
    agent_findings.py        # validate agent findings / citations (D-P6e)
  application/
    tools/                   # registry + search_policy.py, lookup_supplier.py (P1, P2)
    agent.py                 # LangGraph StateGraph, case summary, max turns (D-P6d/f/g/h)
    verify_request.py        # duplicates → bank change → agent → confidence → routing; wired into process_request
  infrastructure/llm/
    client.py · redacting.py # + tools(...) method (D-P6f)
config/confidence.yaml       # P3
```

## Tasks

| # | Task | Files | Tests | Status |
|---|---|---|---|---|
| 1 | Duplicate match + bank-change detection (D-P6b code part, D-P6c) | `domain/duplicates.py`, `domain/bank_change.py` | unit: case 3 → match on reg + VAT, bank change; cases 1, 2, 5, 6 → none; name-only match | ✅ |
| 2 | `tools(...)` on the `LLM` interface + redaction of messages and tool results (D-P6f) | `infrastructure/llm/client.py`, `redacting.py` | unit: fake client — tool result with an IBAN reaches the model as `[IBAN_1]`; blocked call raises | ✅ |
| 3 | Tool registry + two tools (P1, P2) | `application/tools/*` | unit: registry finds both; outputs carry citations; no IBAN field | ✅ |
| 4 | Agent graph, case summary, finding validation (D-P6d/e/g/h) | `application/agent.py`, `domain/agent_findings.py` | unit: scripted fake LLM — tool loop, valid findings kept, uncited dropped, turn limit → failure finding | ✅ |
| 5 | Confidence (D-P6a, P3) | `domain/confidence.py`, `config/confidence.yaml` | unit: each penalty, floor, threshold 90, reasons text | ✅ |
| 6 | Routing (P4, D-P6i) | `domain/routing.py` | unit: rule table; **agent output saying "fast-track" / no findings cannot lift a bank-change case out of High risk** | ✅ |
| 7 | `verify_request` wired into `process_request`; steps (P5); request status = queue; trace URL (D-P6j) | `application/verify_request.py`, `application/process_request.py` | unit: fake LLM end to end; integration: real DB | ✅ |
| 8 | Inbox and basic case page show queue, confidence, reasons, trace link | `templates/*` | unit: renders | ✅ |
| 9 | Exit test on the sample cases (live LLM, skipped without a key): queues per the table above; case 3 both findings; no IBAN in agent trace | `tests/integration/test_verification_e2e.py` | integration | ✅ |
| 10 | Decision-log rows; m1-plan D-P6a/b resolved, Phase 6 links here | `docs/*.md` | — | ✅ |

## Estimate

~3.5 h in the M1 plan; with the `tools(...)` redaction work (task 2) closer to **~4–4.25 h**.

## Build notes (Sat 28 Nov)

- **Live result** (all five onboarding samples, real Opus agent, 28 agent searches, no tool
  errors): 1 Lumen → Fast-track (100) · 2 Brightside → Needs attention (20) · 3 Van der Molen →
  High risk (0; possible duplicate on registration + VAT number, bank change NL47… → NL52…) ·
  5 Hollandia → Needs attention (20) · 6 Scheldt Steel → Needs attention (90).
- **Case 6 decision (B43):** the live agent flagged that case 6's bank details are a bank-portal
  CSV export, not a letter issued by the bank (§3). The user agreed: expected queue changed from
  Fast-track to Needs attention in `facts.yaml` / `answers.yaml` and the Phase 2 / 6 tables.
- **Embeddings switched to OpenAI (T91):** Voyage's free tier (3 requests a minute) made the
  agent's searches fail when several cases ran at once (one clean case even went to High risk via
  a "search could not run" finding). Now `text-embedding-3-small`, 1536 dimensions, migration
  `0004`, KB re-embedded.
- **Tracing fix:** the LangSmith Anthropic wrapper traced `messages.create` but not
  `messages.parse`, so structured calls (gate, classification, extraction, agent final answer)
  were missing from traces since Phase 1. Both are now traced by `traceable`; image data is
  omitted from traced inputs. A request trace now holds all its LLM calls, IBANs as placeholders.
- **Tests:** `tests/test_verification_units.py`, `tests/integration/test_verification_flow.py`,
  `test_verification_e2e.py` (live, incl. a trace scan for IBANs); older Phase 4/5 tests updated
  for the new end steps. Tests switch LangSmith tracing off unless a test turns it on.
- **Demo fix:** supplier-record citations on the case page were labelled "Policy <id>"; the toggle
  now reads "Supplier record" / "Document" / "Policy §x" by citation kind (test in
  `tests/test_health.py`).
