# M1 · Phase 5 — Knowledge base and checks

**Status:** ✅ Complete — signed off Sat 28 Nov 2026. Plan approved Sat 28 Nov 2026 —
decisions D-P5a–l and proposals P1–P7. Tasks 1–9 done; exit test passes.
Part of [m1-plan.md](../m1-plan.md). Decisions: [technical-decisions.md](../technical-decisions.md) ·
[business-assumptions.md](../business-assumptions.md) · policy:
[supplier-onboarding-policy.md](../../sample_data/policy/supplier-onboarding-policy.md).

## Goal

The knowledge base is loaded: the Supplier Onboarding Policy split by section and the supplier
list are embedded with OpenAI (T91; was Voyage) and stored in pgvector, and the supplier list is in the `supplier`
table. A policy search returns the right section. After assembly, `process_request` runs the
**deterministic checks in code** (R22–R25), saves a `check_result` per check, and raises a cited
finding for each failure; checks that need the category are *skipped* when it is unknown (B34).

**Privacy impact (T71, B42):** no check sends data to the LLM, and D-P5c (A, decided 28 Nov) already
keeps bank details out of the embedding provider. `lookup_supplier` returns supplier rows that Phase 6 will pass to
the agent — its output must go through redaction (T71) before reaching the LLM. Policy and
supplier search queries sent to the embedding provider are redacted with the same function (T72).

Out of scope (later phases): the agent and its tools `search_policy` / `lookup_supplier`, duplicate
and bank-change detection, confidence, routing (Phase 6). Phase 5 builds the search functions those
tools will wrap.

## Acceptance criteria

Phase 5 is complete when every box is ticked.

**Exit test**
- [x] Policy sections and supplier records are embedded and stored in pgvector; the supplier list is in the `supplier` table
- [x] A policy search returns the right section for a sample question (e.g. minimum cover → §4.2)
- [x] Each check gives the expected pass / fail / skipped on every sample case (unit tests)
- [x] Each failed check also creates a finding citing its policy section; checks that need the category are listed as skipped when it is unknown
- [x] Check results and findings visible on the basic case page and in the live view
- [x] `uv run pytest` and `uv run pytest -m integration` are green

**Sign-off**
- [x] Decisions made in this phase logged (T80–T84; R22 and R25 reworded; D-P5a resolved)
- [x] Demo shown and approved (Sat 28 Nov)
- [x] Committed and pushed; phase marked ✅ in [m1-plan.md](../m1-plan.md)

## Decisions settled for this phase (Sat 28 Nov)

Each row's last column records the user's choice. Logged as decision-log rows in task 9.

### Knowledge base

| ID | Question | Options | Decision |
|---|---|---|---|
| D-P5a | Retrieval (from m1-plan) | **A** vector search only · **B** hybrid: vector + Postgres full-text, merged by rank | **Decided 28 Nov: B (hybrid)** — needs a full-text column on `kb_chunk` (one migration) and a merge step; merge method in D-P5a2 |
| D-P5a2 | How hybrid results are merged | **A** reciprocal rank fusion, score = Σ 1/(60 + rank) · **B** weighted normalised scores | **Decided 28 Nov: A (RRF)** — no weights to tune |
| D-P5a3 | Full-text language config | **A** `simple` (no stemming; exact tokens for names, registration and VAT numbers) · **B** `english` | **Decided 28 Nov: A (`simple`)** |
| D-P5b | Policy chunking | **A** one chunk per numbered section, sub-sections on their own (§1, §2, §3, §4.1, §4.2, §4.3, §4.4, §5, §6), with the section number and title kept on the chunk for citations · **B** fixed-size chunks with overlap | **Decided 28 Nov: A (per section)** |
| D-P5c | What a supplier chunk's embedded text contains | **A** name, registration number, VAT number, country, category, status — **no IBAN or account holder** (bank details are not sent to Voyage; IBAN matching is exact, in code, from the `supplier` table) · **B** every column incl. IBAN | **Decided 28 Nov: A (no bank details)** |
| D-P5d | How and when the KB and supplier table are loaded | **A** CLI command (`python -m onboarding.kb load`) run by hand, in the README · **B** same CLI, plus a one-shot `kb-load` service in Docker Compose that runs it after migrations; idempotent (skips when the source files' hash is unchanged, otherwise replaces that kind of chunk) · **C** on app startup when the table is empty | **Decided 28 Nov: B (CLI + one-shot compose service)** |
| D-P5e | Source file paths | **A** paths in config, defaulting to `sample_data/policy/…` and `sample_data/suppliers.csv` (files are read, never imported — the architecture rule holds) · **B** copy them into `config/kb/` | **Decided 28 Nov: A (config paths → `sample_data/`)**; CSV is first-load seed only, the DB is the source of truth afterwards |

### Checks

| ID | Question | Options | Decision |
|---|---|---|---|
| D-P5f | Which checks run | **A** the five in the M1 plan (R22–R25): mandatory documents (§3), IBAN checksum (§4.3), insurance valid today + 30 days (§4.1), minimum cover for the category (§4.2), name match across documents (R25) — **plus the two the policy also states**: IBAN on the registration form = IBAN on the bank letter (§4.3), insured name = company name (§4.2) · **B** only the five from the M1 plan | **Decided 28 Nov: A (five + the two policy checks)** |
| D-P5g | R25 "registration number matches across documents" — only the registration form carries a registration number (D-P4a), so there is nothing to compare within a case | **A** drop it from R25 (reword R25: company name and account holder); the registration number is matched against the supplier list in Phase 6 · **B** add `registration_number` to the insurance / bank-letter schemas (changes D-P4a and the committed sample data) | **Decided 28 Nov: A (drop from R25)** — R25 reworded in task 9 |
| D-P5h | How names are compared | **A** normalise then compare equal: lower case, strip punctuation and spaces, drop legal forms (B.V., BV, N.V., Ltd, GmbH…) · **B** fuzzy ratio (`rapidfuzz`) ≥ a threshold · **C** ask the LLM | **Decided 28 Nov: A (normalise + equal)** |
| D-P5i | "Today" for the insurance check | **A** the date the check runs (stored in the check detail); `today` is a parameter so tests fix it (Phase 2 P1) · **B** the email's received date | **Decided 28 Nov: A (date the check runs)** |
| D-P5j | A check whose input value is missing (null), invalid after retry, or not in EUR | **A** outcome *skipped* with the reason in the detail; no extra finding (assembly already raised "missing required value", D-P4k). Non-EUR cover → *skipped* + Data quality finding "cover not in EUR, not converted" · **B** outcome *fail* + finding | **Decided 28 Nov: A (skipped + reason)** |
| D-P5k | Two documents of the same type (B33) | **A** the check runs on each document; one result row per document · **B** check only the first | **Decided 28 Nov: A (each document)** |
| D-P5l | Risk category and severity of each failed-check finding | **A** missing mandatory document → Compliance, high · insurance expired / < 30 days → Compliance, high · cover below minimum → Compliance, high · IBAN checksum fails → Financial & fraud, high · form IBAN ≠ bank-letter IBAN → Financial & fraud, high · account holder ≠ company name → Financial & fraud, high · insured name ≠ company name → Data quality, medium. Every finding cites its policy section (`citation_kind = policy`, ref `§4.2`, text = section text from the KB) · **B** same list, propose different categories / severities | **Decided 28 Nov: A**, plus cover not in EUR → Data quality, low (§4.2, from D-P5j) |

## Proposals in this plan — approved 28 Nov (✅)

| # | Proposal | Alternative |
|---|---|---|
| P1 ✅ | Each check is a **pure function** in `domain/checks/` taking plain values (no ORM) and returning `CheckOutcome` + detail + optional finding draft; a list `CHECKS` runs them in order — adding a check = one function + one list entry | One big function |
| P2 ✅ | Check names (stored in `check_result.check_name`), seven: `mandatory_documents`, `iban_checksum`, `insurance_validity`, `minimum_cover`, `account_holder_match`, `form_iban_match`, `insured_name_match` (`company_name_match` dropped: with D-P5g the two name checks cover it) | — |
| P3 ✅ | Minimum cover per category and the 30-day window live in `config/policy_rules.yaml` (values from §4.1 / §4.2), not in code | Constants in code |
| P4 ✅ | IBAN checksum written in code (ISO 13616 mod-97, ~10 lines) | `schwifty` library |
| P5 ✅ | Search functions `search_policy(query, k)` and `lookup_supplier(query, k)` in `application/kb.py` — hybrid (pgvector cosine + `simple` full-text, merged by RRF; D-P5a/a2/a3), returning ref + title + text + score — Phase 6 wraps them as tools. The query is redacted with the T72 function before `embed_query` (Voyage); the full-text side runs locally on the original query | Built in Phase 6 with the tools |
| P6 ✅ | Live-view step `checks` (detail: each check → pass / fail / skipped); request stays *processing* afterwards (as D-P4l) | One step per check |
| P7 ✅ | KB loader **fails closed** (T71/T72): every chunk text is run through `contains_iban` before embedding; any hit stops the load with an error | Rely on D-P5c only |

## Layout

```
src/onboarding/
  domain/
    policy.py                # split policy Markdown into sections (D-P5b)
    names.py                 # name normalisation (D-P5h)
    iban.py                  # checksum (P4)
    checks/                  # one module per check (P1), CHECKS list
  application/
    kb.py                    # load_kb (policy + suppliers + supplier table), search_policy, lookup_supplier (P5)
    run_checks.py            # load request values → run CHECKS → save check_result + findings
  infrastructure/
    kb_sources.py            # read policy file + suppliers.csv from configured paths (D-P5e)
  kb/__main__.py             # CLI: python -m onboarding.kb load (D-P5d)
config/policy_rules.yaml     # P3
docker-compose.yml           # + kb-load one-shot service (if D-P5d = B)
```

## Tasks

| # | Task | Files | Tests | Status |
|---|---|---|---|---|
| 1 | Policy splitter + supplier CSV reader | `domain/policy.py`, `infrastructure/kb_sources.py` | unit: real policy → the 9 sections with numbers/titles; CSV → 30 records | ✅ |
| 2 | KB loader + CLI + compose service (D-P5c/d/e, P7) | `application/kb.py`, `kb/__main__.py`, `docker-compose.yml` | unit: fake embedder — chunks + supplier rows written; second run skipped; changed file replaces; supplier text has no IBAN / account holder; a chunk holding an IBAN stops the load · integration: real DB | ✅ |
| 3 | `search_policy`, `lookup_supplier` (P5): full-text column + migration, RRF merge, query redaction (T72) | `application/kb.py`, `migrations/` | unit: RRF merge order; fake embedder never receives an IBAN-shaped query · integration (live Voyage, skipped without key): "minimum cover" → §4.2; "bank details change" → §4.3; "Van der Molen" → the existing supplier | ✅ |
| 4 | IBAN checksum + name normaliser | `domain/iban.py`, `domain/names.py` | unit: valid/invalid IBANs from the sample data; legal-form variants | ✅ |
| 5 | Checks (P1, P2, D-P5f/g/i/j/k) + rule config (P3) | `domain/checks/*`, `config/policy_rules.yaml` | unit: pass / fail / skipped for each check; category unknown → skipped; two insurance certificates | ✅ |
| 6 | `run_checks` use case: results + findings with policy citations (D-P5l) + step (P6), wired into `process_request` | `application/run_checks.py`, `application/process_request.py` | unit: fake data → rows; integration: real DB | ✅ |
| 7 | Case page: check results table + findings with citation | `templates/request.html` | unit: renders | ✅ |
| 8 | Exit test: expected outcome of every check on each sample case (from `answers.yaml` values, no LLM) + one live end-to-end case | `tests/unit/test_checks_cases.py`, `tests/integration/test_checks_e2e.py` | unit + integration | ✅ |
| 9 | Decision-log rows; R25 wording (D-P5g); m1-plan D-P5a resolved, Phase 5 links here | `docs/*.md` | — | ✅ |

### Expected check outcomes on the sample cases

| Case | Expected |
|---|---|
All five sample IBANs have a valid checksum, and in every case the form IBAN equals the bank-letter
IBAN (checked against `answers.yaml`, 28 Nov).

| Case | Expected |
|---|---|
| 1 Lumen (IT, EUR 2,000,000) | all 7 pass |
| 2 Brightside (on-site, EUR 1,000,000, no bank letter) | `mandatory_documents` **fail** (bank letter); `minimum_cover` **fail** (< 2,500,000); `insurance_validity`, `insured_name_match` pass; `account_holder_match`, `form_iban_match` skipped (no bank letter); `iban_checksum` pass (form IBAN) |
| 3 Van der Molen (logistics, no insurance) | `mandatory_documents` **fail** (insurance); `insurance_validity`, `minimum_cover`, `insured_name_match` skipped; the rest pass (duplicate / bank change are Phase 6) |
| 5 Hollandia (raw materials, EUR 1,500,000) | all 7 pass (bad-file findings come from assembly) |
| 6 Scheldt Steel (raw materials, EUR 1,250,000) | all 7 pass |

**Decided 28 Nov:** `iban_checksum` checks **every extracted IBAN** (bank letter and registration
form), one result row per IBAN, as with D-P5k.

## Estimate

~3–3.25 h (M1 plan said 2.5 h; +30–45 min for hybrid search — full-text column, migration, RRF merge — and ~10 min for query redaction and the P7 loader guard).

## Build notes (Sat 28 Nov)

- **KB on the stack:** `kb-load` ran after migrations: supplier table seeded 30, policy 9 chunks,
  suppliers 30 chunks; re-running reports *unchanged*. Live Voyage search (re-run with OpenAI after T91): "What is the minimum
  cover?" → §4.2, "A supplier wants to change its bank details" → §4.3, "Van der Molen" →
  Vandermolen Logistics B.V.
- **Checks on the stack:** case 2 (live Claude) → `mandatory_documents` fail (bank letter),
  `minimum_cover` fail (EUR 1,000,000 < EUR 2,500,000), findings cite §3 and §4.2 with the section
  text; shown on the case page. Every sample case gives the expected outcomes in the table above
  (unit test from `answers.yaml`).
- **Voyage rate limit (resolved 28 Nov by switching to OpenAI embeddings, T91):** the Voyage account has no payment method, so it is limited to 3 requests
  and 10K tokens a minute. The KB load fits, but back-to-back live tests (and later the Phase 6
  agent's searches) can hit it; the live Voyage tests skip with that reason instead of failing.
  Adding a payment method in the Voyage dashboard lifts it (free tokens still apply).
- **Data model:** new `kb_source` table and `kb_chunk.search` column (migration `0003`, T82, T80).
- **Layout changes from the plan:** RRF merge and query terms are in `domain/retrieval.py`; the
  policy-rule loader is in `infrastructure/kb_sources.py`; checks are `documents.py`, `bank.py`,
  `insurance.py` under `domain/checks/`. Unit tests are `tests/test_checks.py` (no
  `tests/unit/` folder in this repo).
- **Tests:** `tests/test_checks.py` (every check pass / fail / skipped, expected outcomes per
  sample case), `tests/integration/test_kb_checks.py` (loader, idempotence, IBAN guard, hybrid
  search, redacted query, live embedding search, checks in `process_request`), `test_checks_e2e.py` (live
  stack), case page in `test_web_pages.py`.
