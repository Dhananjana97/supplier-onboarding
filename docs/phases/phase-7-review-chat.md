# M1 · Phase 7 — Human review and chat

**Status:** ✅ Complete — signed off Sat 28 Nov 2026. Plan approved Sat 28 Nov 2026 —
decisions D-P7b–j and proposals P1–P5. Tasks 1–9 done; exit test passes.
Part of [m1-plan.md](../m1-plan.md). Decisions: [technical-decisions.md](../technical-decisions.md) ·
[business-assumptions.md](../business-assumptions.md) · flow: [architecture.md](../architecture.md).

## Goal

The officer can review a routed request on a **full case page**, **approve**, **correct** fields
(save only, B35) or **reject** with a note; every decision is logged (who, when, why). Approval adds
the supplier to the supplier list and the knowledge base. A **case chat** answers questions about
the case using the same tools, with citations, streamed.

**Phase 7 vs Phase 8:** Phase 7 builds everything the case page *shows and does* (content, actions,
chat) as plain, working pages; Phase 8 (UI and usability) owns how they look. Nothing here is
styled beyond what's needed to use it.

Out of scope: re-running checks after a correction (R41a, M3); drafted email to the supplier (R44,
Later); login (B41: fixed demo officer).

**Privacy (T71, T72, B42):** chat questions, case context, history and tool results go through
`RedactingLLM` like every other call. The model answers with `[IBAN_n]`; code puts the real IBAN
back before the officer sees it (D-P7g). New supplier chunks embedded at approval pass the P7
loader guard from Phase 5 (no IBAN to the embedding provider).

## Acceptance criteria

Phase 7 is complete when every box is ticked.

**Exit test**
- [x] The case page shows fields with source quotes, check results, findings by risk category, confidence + reasons, queue and LangSmith link
- [x] An officer approves one demo case, corrects a field in another and rejects the third
- [x] Each decision is logged with who, when and why; the original value is kept next to a correction
- [x] Approval adds (or updates, per D-P7e) the supplier in the supplier list and the knowledge base
- [x] Approval is refused while a mandatory document is missing (B18) — per D-P7b
- [x] The chat answers "why is this High risk?" with citations, streamed
- [x] No IBAN reaches the chat's LLM calls or trace; the officer sees real values
- [x] `uv run pytest` and `uv run pytest -m integration` are green

**Sign-off**
- [x] Decisions made in this phase logged (T92–T96)
- [x] Demo shown and approved (Sat 28 Nov, in Chrome)
- [x] Committed and pushed; phase marked ✅ in [m1-plan.md](../m1-plan.md)

## Decisions settled for this phase (Sat 28 Nov)

D-P7a (who the officer is) is resolved by B41. The user chose option A for every row below (28 Nov);
logged as decision-log rows in task 9.

### Review actions

| ID | Question | Options | Decision |
|---|---|---|---|
| D-P7b | When approval is allowed | **A** from any of the three queues, **except** when the `mandatory_documents` check failed or the registration form is missing (B18, B34) — the button is disabled with the reason; the officer can only reject (B22) · **B** always allowed; the officer is trusted | **Decided 28 Nov: A** — B18 says never approve with a missing document; enforced in code, not only in the UI |
| D-P7c | When a note is required | **A** required for reject, correct, and approving a **High risk** case (the note records e.g. the phone verification §4.3 asks for); optional for approving Fast-track / Needs attention · **B** required for every decision · **C** only for reject (as R41 says) | **Decided 28 Nov: A** — R42 "why" where it matters, no friction on clean cases |
| D-P7d | Which fields can be corrected, and when | **A** any extracted field, including one that was null; only while the request is open (not approved / rejected); original value kept (B35) · **B** only fields that have a value | **Decided 28 Nov: A** — a missed value is the most common thing to fix |
| D-P7e | What approval does to the supplier list when the request matched an existing supplier (D-P6b code match, e.g. case 3) | **A** update that supplier's record (new IBAN / account holder, name), keep the old values in the decision note; no new row · **B** always add a new supplier row · **C** the officer chooses at approval: "same company — update" or "different company — add new" | **Decided 28 Nov: A** — B leaves a real duplicate in the list; C adds a step and a form. Agent-only name matches (no code match) → new row |
| D-P7f | What happens if embedding the new supplier (OpenAI, T91) fails at approval | **A** the approval and supplier row are saved; the KB chunk is retried by the next `kb load` (which also embeds suppliers missing a chunk); a step / log line records it · **B** the whole approval fails and nothing is saved | **Decided 28 Nov: A** — the officer's decision must not depend on an outside service |

### Chat

| ID | Question | Options | Decision |
|---|---|---|---|
| D-P7g | How the answer is streamed, given redaction (a placeholder such as `[IBAN_1]` can arrive split across stream chunks) | **A** add a streaming method to the `LLM` interface (redacted like `tools()`); text is streamed to the browser but held back from the first `[` until the placeholder closes, then the real value is put back · **B** no token streaming: tool calls are shown live as steps, the final answer appears at once · **C** stream tokens with placeholders left in (officer sees `[IBAN_1]`) | **Decided 28 Nov: A** — meets "streamed" and the officer sees real values; B is simpler but fails the acceptance wording |
| D-P7h | Transport | **A** `POST /requests/{id}/chat` saves the question and returns a message id; `GET …/chat/{msg}/stream` is SSE (like T48 / T69) · **B** one streaming HTTP response read with `fetch` | **Decided 28 Nov: A** — same pattern as the live view; HTMX's SSE extension handles it |
| D-P7i | How chat citations are checked | **A** same rule as D-P6e: the model returns citations as structured markers (policy ref, supplier id, document id); code validates each and shows valid ones as links; invalid ones are removed and the answer is marked "contains an unverified claim" · **B** citations shown as the model wrote them | **Decided 28 Nov: A** — R43 "with citations" means checkable citations |
| D-P7j | Chat scope | **A** available on every request, including approved / rejected ones; context = Phase 6 case summary + the last 10 chat messages; tools = the Phase 6 registry; Opus (T53); max 6 turns per answer (as D-P6g) · **B** only on open requests | **Decided 28 Nov: A** — officers ask "why was this rejected?" afterwards too |

## Proposals in this plan — approved 28 Nov (✅)

| # | Proposal | Alternative |
|---|---|---|
| P1 ✅ | Review use cases in `application/review.py`: `approve`, `reject`, `correct_field`; each checks the request status in code (open = fast_track / needs_attention / high_risk), writes a `decision` row with the configured officer (B41), and returns an error the page shows | Logic in the web handlers |
| P2 ✅ | Approved and rejected are final (B20): no undo; the case page becomes read-only except chat | Undo within a few minutes |
| P3 ✅ | Corrections are shown next to the original value ("extracted → corrected by, when, why"); checks, confidence and queue are **not** re-run (B35), and the page says so | — |
| P4 ✅ | Chat reuses the Phase 6 `StateGraph` with a chat system prompt (one graph, two prompts); each answer is one LangSmith trace linked from the message | A separate chat agent |
| P5 ✅ | Full case page content, plain (Phase 8 styles it): header (supplier, queue, confidence + reasons, trace link) · documents with field table (value, normalised, confidence, quote, page, correction) · check results · findings grouped by risk category with citations · decision log · actions · chat panel | — |

## Layout

```
src/onboarding/
  domain/
    review.py                # can_approve(request facts) → ok / reason (D-P7b, D-P7c)
    stream_restore.py        # placeholder-safe stream restore (D-P7g)
  application/
    review.py                # approve / reject / correct_field (P1, D-P7d/e/f)
    chat.py                  # ask(request_id, question) → stream; citation check (D-P7i/j, P4)
  infrastructure/llm/
    client.py · redacting.py # + stream method (D-P7g)
  web/
    review.py                # POST approve / reject / correct
    chat.py                  # POST question, GET SSE stream (D-P7h)
    templates/request.html   # full case page (P5)
```

## Tasks

| # | Task | Files | Tests | Status |
|---|---|---|---|---|
| 1 | Approval rule + note rule (D-P7b/c) | `domain/review.py` | unit: rule table — missing document, form missing, High risk without note | ✅ |
| 2 | Review use cases (P1, P2, D-P7d) | `application/review.py` | unit: each action writes a decision row with officer; final states refuse further actions; correction keeps the original | ✅ |
| 3 | Approval → supplier list + KB (D-P7e/f) | `application/review.py`, `application/kb.py` | unit: new supplier inserted + chunk; matched supplier updated, old values in note; embedding failure → approval saved, chunk added by next `kb load` · integration: real DB | ✅ |
| 4 | Review endpoints + full case page content (P3, P5) | `web/review.py`, `templates/request.html` | unit: page shows every section; disabled approve with reason; correction shown next to original | ✅ |
| 5 | Streaming method + placeholder-safe restore (D-P7g) | `infrastructure/llm/*`, `domain/stream_restore.py` | unit: `[IBAN_1]` split over chunks restored; text before `[` not delayed; fake client never sees an IBAN | ✅ |
| 6 | Chat use case: graph reuse, history, citation check (P4, D-P7i/j) | `application/chat.py` | unit: scripted fake LLM — tool call, valid / invalid citations, history cap | ✅ |
| 7 | Chat endpoints + panel (D-P7h) | `web/chat.py`, templates | unit: POST saves message; SSE yields chunks then done | ✅ |
| 8 | Exit test: approve case 1, correct a field on case 2, reject case 2 or 5; approving case 2 refused (missing bank letter); case 3 chat "why is this High risk?" cites §4.3 / supplier record (live LLM, skipped without key) | `tests/integration/test_review_chat_e2e.py` | integration | ✅ |
| 9 | Decision-log rows; m1-plan Phase 7 links here | `docs/*.md` | — | ✅ |

### Demo note (exit test: "approve one, correct another, reject the third")

With the Phase 6 queues and D-P7b = A: **case 1** (Fast-track) → approve; **case 2** (missing bank
letter) → approve is refused, so **correct** a field then **reject**; **case 3** (High risk) → chat
"why is this High risk?", then approve with a phone-verification note (updates the existing
supplier, D-P7e = A) or reject.

## Estimate

~3 h in the M1 plan; with placeholder-safe streaming (task 5) and the matched-supplier update,
closer to **~3.5–3.75 h**.

## Build notes (Sat 28 Nov)

- **Live result (through the web endpoints):** case 1 approved → Lumen Data Systems B.V. added to
  the supplier list and the KB; case 2 approval refused ("A mandatory document is missing"), a
  field corrected (original kept, shown next to it), then rejected with a note; case 3 chat "Why is
  this High risk?" streamed (65 chunks) with checked citations — the Vandermolen supplier record,
  §5, §4.3 and the registration file — and the new IBAN shown to the officer in full while the
  model and the trace only saw `[IBAN_1]`.
- **Plan conflict found:** the demo note above suggests approving case 3 with a phone-verification
  note, but case 3 has no insurance certificate, so D-P7b refuses approval — case 3 can only be
  rejected. The "approval updates the matched supplier" path (D-P7e) is tested with case 1 made to
  match a pre-inserted supplier (documents complete).
- **Data model:** migration `0005` adds `chat_message.unverified` and `langsmith_trace_url` (T96).
  `created_at` is now also set in Python, so rows written in one transaction keep their order
  (Postgres `now()` is per transaction) — no migration.
- **Layout changes from the plan:** review and chat routes live in `web/app.py` (no separate
  `web/review.py` / `web/chat.py`); chat rendering is `views.render_answer`; the shared tool loop is
  `agent.run_tool_loop`; citation checking is `domain/chat_citations.py`.
- **Tests:** `tests/test_review_chat_units.py`, `tests/integration/test_review_chat_flow.py`,
  `test_review_chat_e2e.py` (live).
- **Demo (Chrome):** case 1 came in as High risk because Lumen had already been approved earlier
  that day, so approving it with a note updated the existing record ("no changes"), showing D-P7e;
  case 2 approval blocked, phone corrected, rejected; case 3 chat answered with §5, §4.3, §3, the
  supplier record and two files cited. Open for Phase 8: chat answers show Markdown (`**bold**`)
  as raw text.
