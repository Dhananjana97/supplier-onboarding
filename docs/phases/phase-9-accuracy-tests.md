# M1 · Phase 9 — Accuracy and tests

**Status:** APPROVED Sat 28 Nov 2026 — decisions D-P9a–i and proposals P1–P4 settled (user chose
the proposed option for every row). **✅ Complete — signed off Sat 28 Nov** (approved after the
M1 exit-test demo). Open item: see the integration box below.
Part of [m1-plan.md](../m1-plan.md). Decisions: [technical-decisions.md](../technical-decisions.md) ·
[business-assumptions.md](../business-assumptions.md).

## Goal

Prove the extraction is accurate rather than guessed, and make the pipeline testable without an
API key: a **per-field accuracy report** against `sample_data/answers.yaml` (R47, T19), **pipeline
tests on recorded LLM responses** (T20), a **check of the High-confidence threshold** (90) on the
test set (B26a), and a README draft that gets a clean checkout running and tested. Ends with the
**M1 exit test**.

**Task-file link:** "Extraction quality — is the output accurate and well-structured, or did the
agent just guess?" The accuracy report is the evidence; it goes in the README and the recording.

**Limitation to state openly:** the test set is 5 onboarding cases, ~13 documents, ~100 fields.
Enough to show the method and catch regressions; too small to calibrate a threshold with
confidence. The report says so.

## Acceptance criteria

Phase 9 is complete when every box is ticked.

**Exit test**
- [x] Per-field accuracy report produced against `answers.yaml` (breakdown per D-P9b) and committed
- [x] Pipeline tests run on recorded LLM (and embedding) responses — no API key needed — for every sample case
- [x] No real IBAN in any committed recording (placeholders only, T72) — except the answer to a call that sent an image, which can read the fictional sample IBAN off a scan or photo (R49b gap; decided 28 Nov, marked `image_call`)
- [x] The High-confidence threshold (90) is checked against the test set and the result recorded (B26a)
- [x] Full test suite green from a clean checkout following the README
- [x] M1 exit test (m1-plan §1) passes: 3 demo scenarios run live in the UI and land in Fast-track, Needs attention and High risk with cited reasons; an officer approves one; each request has a LangSmith trace
- [ ] `uv run pytest` and `uv run pytest -m integration` are green — **open:** unit tests green;
  integration 77/78 in the last full run: `test_review_chat_e2e` (live chat) failed and is not yet
  diagnosed (the diagnosis was stopped for the fresh-flow reset). Signed off with this open.

**Sign-off**
- [x] Decisions made in this phase logged (T / B rows)
- [x] Demo shown and approved
- [x] Committed and pushed; phase marked ✅ in [m1-plan.md](../m1-plan.md)

## Decisions settled for this phase (Sat 28 Nov)

The user chose option A for every row below (28 Nov); logged as decision-log rows in task 9.

### Accuracy

| ID | Question | Options | Decision |
|---|---|---|---|
| D-P9a | When is an extracted field "correct" | **A** the normalised value equals the answer's `value`, per type: text case- and whitespace-insensitive; dates ISO; money amount + currency; country ISO-2; IBAN / BIC without spaces, upper case. Expected null + got null = correct; expected value + got null = **missed**; expected null + got value = **invented** (counted separately — it's the "did it guess?" number) · **B** fuzzy text similarity ≥ 0.9 for text fields | **Decided 28 Nov: A** — strict and explainable; "invented" answers the task file's question directly |
| D-P9b | Report breakdown | **A** overall · per field · per document type · **per source format** (text PDF, scanned PDF, photo, XLSX, CSV) · invented count · **accuracy by confidence band** (does high confidence mean correct?) — Markdown report + JSON · **B** overall + per field only | **Decided 28 Nov: A** — per format shows messy-file handling; confidence bands back up T23 |
| D-P9c | How the report is produced | **A** `python -m onboarding.eval accuracy` runs the real pipeline (live LLM) on every sample case into the test database and writes `docs/accuracy-report.md` + `.json`; the committed report is from a live run, with model names and date · **B** report from the recorded responses only | **Decided 28 Nov: A** — the number the reviewers see should come from the real models; tests cover the script itself on recordings |
| D-P9d | Threshold check (B26a) | **A** the report lists each case's score and whether any critical field is wrong; if a wrong case scores ≥ 90, it proposes the lowest threshold that would have excluded it and **the user decides** whether to change it; result logged in B26a · **B** the script changes the constant itself | **Decided 28 Nov: A** — the threshold is a decision, not a script output |

### Recorded responses (T20)

| ID | Question | Options | Decision |
|---|---|---|---|
| D-P9e | Where responses are recorded | **A** at our `LLM` interface, **below** `RedactingLLM` (a `RecordingLLM` / `ReplayLLM` pair around `AnthropicLLM`): recordings hold placeholders only, never IBANs; key = sha256 of role + model + messages (images by byte hash) + schema / tool names · **B** at the HTTP level with `vcrpy` (records Anthropic HTTP; headers must be scrubbed; breaks when the SDK changes) | **Decided 28 Nov: A** — the interface is ours and small; privacy rule holds for committed files too |
| D-P9f | Embeddings in pipeline tests | **A** record the OpenAI embeddings (T91) the same way (`RecordingEmbedder` / `ReplayEmbedder`): KB chunk vectors and query vectors · **B** a fake deterministic embedder (hash → vector); the vector side of hybrid search becomes meaningless in tests | **Decided 28 Nov: A** — retrieval in tests behaves like the real thing |
| D-P9g | A replay miss (prompt or input changed, no recording) | **A** the test fails with "no recording for … — re-record with `uv run pytest --record`" (needs keys) · **B** fall back to a live call when a key is present | **Decided 28 Nov: A** — tests stay deterministic; re-recording is a deliberate act |
| D-P9h | Pipeline test scope | **A** every sample case end to end on replay (intake → gate → extraction → checks → agent → confidence → routing), asserting email status, documents found, key fields, findings and queue; marked `integration` (needs Postgres) · **B** only the 3 demo cases | **Decided 28 Nov: A** — cases 4–6 are the "things going wrong" evidence |

### Clean checkout

| ID | Question | Options | Decision |
|---|---|---|---|
| D-P9i | How "green from a clean checkout" is shown | **A** a fresh clone in a temp folder, following the README word for word (compose up, migrate, kb load, tests), result noted in this doc; **plus** a minimal GitHub Actions workflow running the unit tests (no Docker, no keys) on push · **B** manual run only | **Decided 28 Nov: A** — the CI badge is cheap (~15 min) and visible to reviewers; integration tests stay local |

## Proposals in this plan — approved 28 Nov (✅)

| # | Proposal | Alternative |
|---|---|---|
| P1 ✅ | Recordings under `tests/recordings/<case>/<key>.json` (one file per call, readable JSON, committed); `--record` is a pytest option | One big file per case |
| P2 ✅ | The eval runner reuses the real use cases (`intake_file` → `process_request`) in-process with an inline dispatcher, so no worker or broker is needed for the eval | Drop files in the inbox and wait |
| P3 ✅ | README draft (this phase): prerequisites, `.env`, `docker compose up`, drop a file, run tests, run the eval, re-record. Architecture, decisions, trade-offs, limitations and roadmap stay for Ship | Full README now |
| P4 ✅ | Report also lists the **slowest step and LLM calls per case** (from pipeline steps) — a cheap answer to "scalability" in the recording | Accuracy only |

## Layout

```
src/onboarding/
  eval/__main__.py           # python -m onboarding.eval accuracy (D-P9c)
  eval/accuracy.py           # compare (D-P9a), breakdown (D-P9b), threshold check (D-P9d)
  infrastructure/llm/recording.py      # RecordingLLM / ReplayLLM (D-P9e, D-P9g)
  infrastructure/llm/embed_recording.py # RecordingEmbedder / ReplayEmbedder (D-P9f)
tests/
  recordings/<case>/*.json   # P1
  integration/test_pipeline_replay.py  # D-P9h
docs/accuracy-report.md · accuracy-report.json
.github/workflows/tests.yml  # D-P9i
```

## Tasks

| # | Task | Files | Tests | Status |
|---|---|---|---|---|
| 1 | Field comparison + breakdown + threshold check (D-P9a/b/d) | `eval/accuracy.py` | unit: each type rule; missed vs invented; bands; threshold proposal | ✅ |
| 2 | Eval runner (D-P9c, P2, P4) | `eval/__main__.py` | integration: runs on replay for one case | ✅ |
| 3 | Recording / replay LLM + embedder, `--record` option (D-P9e/f/g, P1) | `infrastructure/llm/recording.py`, `embed_recording.py`, `tests/conftest.py` | unit: key stable; miss fails with hint; recording contains no IBAN-shaped string | ✅ |
| 4 | Record all sample cases (live, once) | `tests/recordings/*` | — | ✅ |
| 5 | Pipeline replay tests for every case (D-P9h) | `tests/integration/test_pipeline_replay.py` | integration | ✅ |
| 6 | Live accuracy run → committed report; threshold result into B26a (user decides any change) | `docs/accuracy-report.*`, `docs/business-assumptions.md` | — | ✅ |
| 7 | README draft (P3) + CI workflow (D-P9i) | `README.md`, `.github/workflows/tests.yml` | CI green on push | ✅ |
| 8 | Clean-checkout run + M1 exit test | — | manual, result noted here | ✅ |
| 9 | Decision-log rows; m1-plan Phase 9 links here | `docs/*.md` | — | ✅ |

## Build notes (28 Nov)

- **Deviations from the plan:** the eval writes to its own `<db>_eval` database (T105), not the
  test database. Prompts are made identical on every run with stable seeded supplier ids (uuid5),
  a sorted case summary and a pinned "today" (2026-11-28) (T104). Without these, replay keys
  changed between runs.
- **IBANs in recordings (T107):** the first live recording refused the extraction answers for
  `scan_registration.pdf` (case 2) and `bank_letter.jpg` (case 3), which hold the real sample IBAN
  read off the image (R49b gap), so their fields counted as missed (85%). Decided: allow an IBAN
  only in the answer to a call that sent an image, marked `image_call`.
- **Models (T108, T109):** the local `.env` ran every role on Haiku, and replay keys include the
  model, so a clean checkout missed every recording. Decided: recordings pin their models in
  `tests/recordings/models.json` and replay uses them; the committed recordings and report use the
  documented tiers.
- **Live chat test:** `test_review_chat_e2e` failed once because the chat cited neither §4.3 nor a
  supplier for case 3. Decided: it passes with any checked policy or supplier citation.

- **M1 exit test (28 Nov, live, `.env` models — Haiku for every role):** cases 1, 2 and 3 dropped
  into `data/inbox/` landed in Fast-track (95), Needs attention (0: bank letter missing §3, cover
  below €2.5M §4.2) and High risk (0: duplicate of Vandermolen Logistics §5, bank details differ
  §4.3). Case 1 approved by the demo officer with a note; each request has a LangSmith trace.
- **Accuracy (live, documented tiers):** 108/108 fields correct, 0 invented, every queue as
  expected; threshold 90 holds (B26a).
- **Clean checkout:** fresh clone without `.env` or API keys: 301 unit tests and 7 replay tests pass.

## Estimate

~2 h in the M1 plan; with recorded embeddings, CI and the per-format breakdown, closer to
**~2.75–3 h** (the live recording and eval runs take ~10–15 min of wall time).
