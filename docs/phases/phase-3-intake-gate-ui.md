# M1 · Phase 3 — Intake, gate and live UI skeleton

**Status:** ✅ Complete — signed off Sat 28 Nov 2026. Plan approved Sat 28 Nov 2026 —
decisions D-P3a–k and proposals P1–P6. Tasks 1–12 done; exit test passes.
Part of [m1-plan.md](../m1-plan.md). Decisions: [technical-decisions.md](../technical-decisions.md) ·
[business-assumptions.md](../business-assumptions.md) · flow: [architecture.md](../architecture.md)
(workflow diagram, steps A–J).

## Goal

A `.eml` dropped in `data/inbox/` is saved, gated (onboarding / not onboarding / flagged) and, if
onboarding, turned into an onboarding request with its attachment rows; `start_request` hands it
to a stub `process_request`. The officer sees all of it live in the inbox and a per-email live
view, and can decide flagged emails.

Out of scope (later phases): reading, classifying or extracting attachments (Phase 4); the case
page (Phase 7); outbox / sweeper (M2).

## Acceptance criteria

Phase 3 is complete when every box is ticked.

**Exit test**
- [x] Dropping each Phase 2 `.eml` in `data/inbox/` gives the right email status (onboarding / not onboarding + reason)
- [x] The file moves to `processed/` (or `failed/` if unreadable); a repeated Message-ID is skipped
- [x] Each onboarding email creates one request with the right attachment rows (real type, size, hash; inline images skipped)
- [x] A flagged email waits; the officer's mark onboarding / not onboarding is logged and starts or stops it
- [x] `process_request` is reached through `start_request` (stub after intake at this point)
- [x] The inbox and live view update without a page refresh
- [x] `uv run pytest` and `uv run pytest -m integration` are green

**Sign-off**
- [x] Decisions made in this phase logged (T64–T70, B39–B41; R3 updated; D-P3a/b, D-P7a resolved)
- [x] Demo shown and approved (Sat 28 Nov)
- [x] Committed and pushed; phase marked ✅ in [m1-plan.md](../m1-plan.md)

## Decisions settled for this phase (Sat 28 Nov)

Logged as decision-log rows in task 12.

| ID | Decision | Alternatives not chosen | Log |
|---|---|---|---|
| D-P3a | Watcher runs as **its own small Docker Compose service** (`intake`), same image, different command | Background task inside the FastAPI app (runs per uvicorn worker, dies with the app) | T |
| D-P3b | **Polling loop every ~1 s**; also picks up files already in the folder at start | `watchdog` file events | T |
| D-P3c | Half-written files: **only `*.eml`, and only once the size is unchanged across two polls** | Size check only; name check only | T |
| D-P3d | Gate rules: **one rule** — onboarding wording (keywords, P5) **and** ≥1 attachment → onboarding; **everything else → LLM** (Haiku, T53) | Add "no attachment + no wording → not onboarding"; no rules, always LLM | T + B |
| D-P3e | LLM gate returns **`onboarding · not_onboarding · unsure` + reason** (structured output); *unsure* → flagged (B32) | Yes/no + confidence with a threshold | T |
| D-P3f | **R3 kept, narrowed:** it applies only when the gate says *onboarding* (e.g. "please find attached…" with nothing attached) → request created; Phase 4 assembly adds a "no attachment" finding. Case 4 (no attachment, sales pitch) → not onboarding | Drop R3 | B; R3 wording updated |
| D-P3g | Unparseable `.eml` → **email row with status *failed*** + reason, Message-ID = `sha256:<file hash>`; shown in the inbox; file moved to `failed/` | `failed/` + log only, no row | T |
| D-P3h | File type from bytes: **`filetype` library**; CSV fallback = no signature, decodes as text, name ends in `.csv` | Own signature table; `python-magic` (needs `libmagic`) | T |
| D-P3i | **D-P7a resolved now: fixed demo user** — one officer name from config (e.g. `Demo Officer`), no login; used for every decision row | Name picked on the page; simple login; placeholder until Phase 7 | B; D-P7a marked resolved in m1-plan |
| D-P3j | Inbox list: **HTMX polling every 2 s**; the per-email live view uses SSE (T48) | SSE for the inbox too | T |
| D-P3k | **Build after Phase 2 is committed** (the Phase 2 agent is editing `pyproject.toml`, `uv.lock`, `config.py`, `Dockerfile`); tests use the Phase 2 `.eml` files directly | Separate worktree now; new files only, in this checkout | — |

## Proposals in this plan — approved 28 Nov

All six approved as written (left-hand column).

| # | Proposal | Alternative |
|---|---|---|
| P1 | Pipeline steps written in Phase 3: `received`, `gate` (detail: method, decision, reason), `request_created`, `attachments_stored` (detail: per file type/size, skipped inline images), `process_request` (stub: `started` → `done`, "extraction comes in Phase 4") | Fewer, coarser steps |
| P2 | Inline image = `Content-Disposition: inline` **or** a `Content-ID` on an `image/*` part; skipped and listed in the step detail | Keep inline images as attachments |
| P3 | Attachment storage path `storage/<request_id>/<attachment_id>-<filename>`; raw `.eml` at `storage/emails/<email_id>.eml` (T49 local volume, behind a `FileStorage` interface) | Content-addressed by sha256 |
| P4 | Watcher and intake are separate code: watcher only finds files and calls `intake_file(path)`; `intake_file` does parse → save → move → send (T28: IMAP can be added later) | One module |
| P5 | Gate keywords live in config (`config/gate.yaml`), not code | Hard-coded list |
| P6 | Inbox shows one row per email: received time, sender, subject, email status + reason, gate method, request status (when there is one), link to live view; flagged emails get the two buttons + note field in the live view | Separate tables for emails and requests |

## Layout

```
src/onboarding/
  domain/
    email.py                 # ParsedEmail, ParsedAttachment value objects
    file_type.py             # detect_type(bytes, filename) → pdf · png · jpg · xlsx · csv · docx · unknown
    gate.py                  # pure rules → onboarding · unclear (+ reason)
  application/
    intake.py                # intake_file(path): parse → skip known Message-ID → save row + raw file → move → send process_email
    gate.py                  # process_email use case: rules → LLM if unclear → status/reason/method; create request + attachments
    requests.py              # start_request(request_id); stub process_request
    flagged.py               # mark_onboarding / mark_not_onboarding (decision row)
    steps.py                 # record_step(...) helper for pipeline_step rows
  infrastructure/
    eml_reader.py            # stdlib email → ParsedEmail (inline-image rule P2)
    storage.py               # FileStorage interface + local volume (T49)
  worker/
    tasks.py                 # process_email, process_request (stub)
    watcher.py               # polling loop → intake_file (D-P3a/b/c)
  web/
    inbox.py                 # GET /, GET /inbox/rows (HTMX partial)
    live.py                  # GET /emails/{id}, GET /emails/{id}/steps/stream (SSE), POST mark onboarding / not
    templates/inbox.html · email.html · _rows.html · _step.html
config/gate.yaml             # P5
docker-compose.yml           # + intake service (if D-P3a = A); shared data/ + storage volume
```

## Tasks

| # | Task | Files | Tests | Status |
|---|---|---|---|---|
| 1 | Value objects + `.eml` reader (headers, body text, attachments, inline-image skip) | `domain/email.py`, `infrastructure/eml_reader.py` | unit: parse each fixture/Phase 2 `.eml`; inline image skipped; missing body; broken file raises | ✅ |
| 2 | File-type detection from bytes (D-P3h) | `domain/file_type.py` | unit: each Phase 2 format, corrupt PDF, `.docx`, renamed file (name says PDF, bytes say PNG) | ✅ |
| 3 | File storage interface + local volume (P3) | `infrastructure/storage.py` | unit: save/read/path; integration: shared volume visible to app and worker | ✅ |
| 4 | Step recorder | `application/steps.py` | unit: started/done/failed with detail and timing | ✅ |
| 5 | Intake use case (P4, D-P3g) | `application/intake.py` | unit: new email saved + moved + message sent after commit; repeated Message-ID skipped; unreadable → failed | ✅ |
| 6 | Watcher (D-P3a/b/c) + compose service | `worker/watcher.py`, `docker-compose.yml` | unit: picks only stable `*.eml`; picks files present at start · integration: drop file → email row | ✅ |
| 7 | Gate rules (D-P3d, P5) + LLM gate (D-P3e, Haiku via wrapper) + `process_email` | `domain/gate.py`, `application/gate.py`, `config/gate.yaml`, `worker/tasks.py` | unit: rules table; fake LLM returns each decision; status/reason/method saved | ✅ |
| 8 | Request + attachment rows, `start_request`, stub `process_request` (pending → processing atomic, step written) | `application/requests.py`, `worker/tasks.py` | unit: one request per email; attachment type/size/hash; second `start_request` is a no-op | ✅ |
| 9 | Flagged email actions; officer name from config (D-P3i) | `application/flagged.py`, `web/live.py`, `infrastructure/config.py` | unit: mark onboarding → request + start; mark not onboarding → status + note; decision row with the configured officer each time | ✅ |
| 10 | Inbox page + live view (SSE per T48, D-P3j) | `web/inbox.py`, `web/live.py`, `templates/*` | unit: pages render; SSE yields new steps · integration: drop file, stream shows steps | ✅ |
| 11 | Phase exit test against the Phase 2 `.eml` files (live LLM gate, skip without key) | `tests/integration/test_intake_e2e.py` | integration | ✅ |
| 12 | Decision-log rows for D-P3a–j; R3 wording (D-P3f); m1-plan: D-P3a/b and D-P7a marked resolved, Phase 3 links to this doc; README (how to drop a file) | `docs/*.md`, `README.md` | — | ✅ |

## Estimate

~3 h (as in the M1 plan). Deadline Sun 29 Nov 12:00; Phases 4–8 still ~15.5 h after this.

## Build notes (Sat 28 Nov)

- **Exit test run:** all six Phase 2 emails dropped into the running stack — cases 1, 2, 3, 5, 6
  onboarding by the rule, case 4 *not onboarding* by the live LLM gate ("unsolicited sales
  pitch…"); each onboarding email has its request (status *processing* after the stub) and the
  right attachment rows; files moved out of the inbox; the SSE stream sends the steps.
- **Layout changes from the plan:** the Celery sender lives in `worker/dispatch.py` behind an
  `application/ports.py` `Dispatcher` interface (T70); page queries are in `web/views.py` and all
  routes in `web/app.py` (no separate `inbox.py` / `live.py`); the gate keyword loader is
  `infrastructure/gate_config.py`. The old status page moved to `/status`; `/` is the inbox.
- **SSE detail:** the stream re-reads all steps each second and sends only the ones whose
  rendering changed (comparing timestamps could miss a step committed by another process).
- **New dependencies:** `filetype` (T68), `python-multipart` (FastAPI forms).
- **E2E test data:** `tests/integration/test_intake_e2e.py` drops the samples into the real
  `data/inbox/` with Message-IDs ending `.e2e-<run>@…`, so those emails appear in the dev inbox.
- **Tests:** `tests/test_intake_units.py` (reader, file types, gate rule, storage, watcher),
  `tests/integration/test_intake_flow.py` (use cases), `test_web_pages.py`, `test_intake_e2e.py`.

## Privacy impact (T71, added 28 Nov after the build)

The LLM gate (D-P3e) sends the email subject and body to the LLM **without redaction**: T71 / B42
(no sensitive data to the LLM) was decided after Phase 3 was built. Once the redaction step exists
(Phase 4: the `RedactingLLM` wrapper, T72), the gate gets it automatically once `get_llm()` returns
the wrapper. Not changed in Phase 3 code.
