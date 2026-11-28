# M1 · Phase 4 — Reading, classification and extraction

**Status:** ✅ Complete — signed off Sat 28 Nov 2026. Plan approved Sat 28 Nov 2026 —
decisions D-P4b–l and proposals P1–P7. Tasks 1–11 done; exit test passes.
Part of [m1-plan.md](../m1-plan.md). Decisions: [technical-decisions.md](../technical-decisions.md) ·
[business-assumptions.md](../business-assumptions.md) · flow: [architecture.md](../architecture.md).

## Goal

`process_request` replaces its Phase 3 stub: every attachment of the request is read into pages
(Markdown or image), every page is classified, neighbouring pages of the same type are grouped into
documents, every known document is extracted against its schema (value + confidence + source quote,
validated, retried once, normalised), and the request is **assembled** (slots, assembly findings,
supplier category). The results show on a basic read-only case page and in the live view.

**Privacy impact (T71, B42, added 28 Nov after approval):** sensitive data must not be sent to the
LLM. Settled by T72 (TQ11): every IBAN-shaped string in text is replaced by `[IBAN_n]` inside a
`RedactingLLM` wrapper around the `LLM` interface, which blocks a call that still holds one; the
model returns placeholders in values and quotes and code swaps the real IBANs back **before**
D-P4g validation and D-P4f caps. Built as task 3a, before classification. Not covered in M1:
images and scanned pages (R49b, TQ12 — case 3 `bank_letter.jpg` still reaches vision) and other
personal data (R49c).

Out of scope (later phases): policy / IBAN / insurance / name-match checks (Phase 5); agent,
confidence score and routing (Phase 6); full case page, corrections and chat (Phase 7); per-field
accuracy script and recorded LLM responses (Phase 9); UI look and usability (Phase 8).

## Acceptance criteria

Phase 4 is complete when every box is ticked.

**Exit test**
- [x] Each Phase 2 file is read to Markdown pages or images (text PDF, scanned PDF, XLSX, CSV, PNG, JPG)
- [x] Every page is classified with type, confidence and reason; the merged PDF (case 6) yields 2 documents
- [x] Every field has value + confidence + source quote, or null when not found; values normalised
- [x] The corrupt PDF and the .docx (case 5) are marked failed / unsupported and the request still completes
- [x] Request assembly: slots filled; assembly findings created (scope per D-P4k) incl. duplicate type
- [x] Results visible on a basic case page
- [x] No IBAN in text reaches the LLM or LangSmith (placeholders only); a call still holding one is blocked; extracted IBANs are the real values (T72)
- [x] `uv run pytest` and `uv run pytest -m integration` are green

**Sign-off**
- [x] Decisions made in this phase logged (T73–T79; T43 and T72 wording amended; D-P4b resolved)
- [x] Demo shown and approved (Sat 28 Nov)
- [x] Committed and pushed; phase marked ✅ in [m1-plan.md](../m1-plan.md)

## Decisions settled for this phase (Sat 28 Nov)

Already settled: D-P4a (field list, T63), T32/T33 (readers → Markdown), T34/T35 (page
classification + grouping), T36 (split documents not merged), T37 (low classification confidence
still extracted), T11 (validate-and-retry), T43 (files concurrent inside `process_request`), T45
(bad file counts as done).

The user chose the option in the "Decision" column for every row (28 Nov). Logged as
decision-log rows in task 11.

| ID | Question | Options | Decision |
|---|---|---|---|
| D-P4b | When is a PDF page "scanned" (sent as an image)? | **A** page text layer has < 20 non-space characters → render as image · **B** render every PDF page as an image as well and send both | A — text pages stay cheap Markdown; B doubles cost for no gain on our files |
| D-P4c | Image size for vision (was D-P4b in m1-plan) | **A** render scanned pages at 150 DPI; downscale every image (PNG/JPG too) so the long edge ≤ 1568 px (the size Claude works at; larger is downscaled by the API anyway) · **B** 200 DPI, no resize · **C** 300 DPI | A — fewer bytes, same result |
| D-P4c2 | Max pages per extraction call | **A** all pages of a document, cap 10; pages over the cap are not sent and a Data quality finding says so · **B** no cap | A — a guard costs one line; our documents are 1–2 pages |
| D-P4d | Classification call granularity | **A** one Haiku call **per file**, returning a type + confidence + reason **per page** · **B** one Haiku call **per page** (T35 read literally) | A — the model sees neighbouring pages, so a continuation page (e.g. insurance terms on p.2) is not called *unknown*; still one result per page. B is simpler and shows one live-view step per page |
| D-P4e | What happens to *unknown* pages | **A** grouped like others into a `document` row with type *unknown*, status *skipped* (new enum value, no migration), not extracted; listed on the case + Data quality finding (low) · **B** page rows only, no document row | A — R16 "listed on the case" falls out naturally |
| D-P4f | Where field confidence comes from (R18) | **A** model self-reports 0–1 per field, then code lowers it: quote not found in the page text (text pages) → cap 0.5; still invalid after retry → cap 0.3 · **B** model self-report only · **C** code only, from fixed bands (valid + quote found → 0.9, etc.) | A — T23 says don't trust self-report alone; this adds cheap measurable signals |
| D-P4g | What validation sends a field back for the retry | **A** value must parse for its type (date, money, country, IBAN *format*, BIC, email, choice in list) **and** the quote must contain the value (text pages); required-but-null fields are asked once more. **IBAN checksum is not part of it** — left to the Phase 5 check (R23) so the model is never pushed to "fix" an IBAN · **B** same, but include the IBAN checksum | A — a retry that makes an invalid IBAN valid would hide a fraud signal |
| D-P4h | Field still invalid after the retry | **A** keep the raw value, normalised value null, confidence capped (D-P4f) · **B** set the value to null | A — officer sees what the document says |
| D-P4i | Normalisation (R20) | **A** in code: dates day-first (European) via `python-dateutil` → ISO; money → `{amount, currency}` with an own parser (`€`, `EUR`, `1.000.000,00` and `1,000,000.00`); country name/code → ISO-2 via `pycountry`; IBAN/BIC → no spaces, upper case · **B** same, but own small tables instead of `dateutil` / `pycountry` · **C** the model returns a normalised value next to the raw one and code only validates it | A — deterministic (T12), two small well-known libraries |
| D-P4j | How files run concurrently in `process_request` | **A** `ThreadPoolExecutor` (4 workers) with the existing sync LLM client; T43 wording changed from "asyncio" to "threads" · **B** asyncio as T43 says, which needs an async version of the LLM wrapper | A — no second client; LLM calls are I/O so threads give the same speed |
| D-P4k | Which findings the **assembly** step creates (vs Phase 5 checks) | **A** assembly: *file could not be read* (T45), *unknown document* (R16), *duplicate document type* (B33), *registration form missing* + category unknown (B34), *no attachment* (D-P3f), *missing required value* per null required field. Missing insurance / bank letter left to the Phase 5 mandatory-documents check (R22), so no finding is raised twice · **B** assembly also raises missing insurance / bank letter; R22 then only writes a check result | A — one owner per finding. m1-plan's "missing-document findings" criterion is reworded to match |
| D-P4l | Request status when Phase 4 ends (checks / routing not built yet) | **A** stays *processing*; last step `assemble_request` done with "checks come in Phase 5" (same pattern as the Phase 3 stub) · **B** temporarily set *needs_attention* | A — no status that Phase 6 has to undo |

## Proposals in this plan — approved 28 Nov

All seven approved as written (left-hand column).

| # | Proposal | Alternative |
|---|---|---|
| P1 | Pages: PDF = one page per PDF page; XLSX = one page per non-empty sheet; CSV = one page; PNG/JPG = one page | XLSX = whole workbook as one page |
| P2 | Rendered page images stored at `storage/<request_id>/pages/<attachment_id>-p<N>.png` behind the Phase 3 `FileStorage`; path in `page.image_path` | Render on the fly, never stored |
| P3 | Extraction model built at runtime from `DocumentSchema` (Pydantic `create_model`): each field → `{value, confidence, source_quote, page_number}`; the retry call gets only the failed fields + the reason each failed | One Pydantic class per type in code |
| P4 | Prompts as plain text files in `src/onboarding/application/prompts/` (classify, extract, retry), loaded at start | Prompts inline in Python |
| P5 | Live-view steps: `read_file` (per file: pages, scanned pages), `classify` (per file: type per page), `group` (documents found), `extract` (per document: fields found / null / retried), `assemble_request` (slots + findings) | One coarse step per file |
| P6 | Basic case page `GET /requests/{id}` (read-only): files + status, pages with type / confidence / reason, documents with a field table (value, normalised, confidence, quote, page), findings; linked from the inbox row | Results only inside live-view step details |
| P7 | Main dependencies added: `pymupdf4llm`, `pymupdf`, `openpyxl`, `pillow` (move from `samples` group), plus `python-dateutil`, `pycountry` if D-P4i = A | — |

## Layout

```
src/onboarding/
  domain/
    pages.py                 # PageContent value object (markdown | image), ReadResult
    grouping.py              # group_pages(classified pages) → document spans (T35)
    extraction.py            # build extraction model from DocumentSchema; validate fields (D-P4g)
    normalise.py             # dates, money, country, IBAN, BIC (D-P4i)
    confidence_field.py      # field-confidence caps (D-P4f)
    assembly.py              # slots + assembly findings (D-P4k), supplier category
    redaction.py             # IBAN-shaped regex → [IBAN_n] + map; restore; contains_iban (T72)
  application/
    reading.py               # read_attachment(attachment) → pages saved
    classify.py              # classify pages (D-P4d)
    extract.py               # extract document: call → validate → retry once → normalise → save
    process_request.py       # replaces the Phase 3 stub: files concurrent (D-P4j) → assemble
    prompts/classify.txt · extract.txt · retry.txt
  infrastructure/
    readers/pdf.py · xlsx.py · csv.py · image.py    # bytes → pages (T32, T33, D-P4b, D-P4c)
    llm/redacting.py         # RedactingLLM: wraps LLM, redact → fail-closed check → call → restore; get_llm() returns it (T72)
  web/
    requests.py              # GET /requests/{id} (P6)
    templates/request.html
```

## Tasks

| # | Task | Files | Tests | Status |
|---|---|---|---|---|
| 1 | Readers: PDF (pymupdf4llm, scanned-page rule, render), XLSX, CSV, image (resize) | `infrastructure/readers/*`, `domain/pages.py` | unit: every Phase 2 format → expected pages; scanned PDF → images; corrupt PDF raises; renamed file uses detected type | ✅ |
| 2 | `read_attachment` use case: pages saved; unsupported / failed attachment status + error (T45) | `application/reading.py` | unit: each status; .docx → unsupported; corrupt → failed | ✅ |
| 3a | IBAN redaction (T72): pure redact / restore / check in `domain/redaction.py`; `RedactingLLM` wrapper (`text` + `structured`, placeholders restored in the parsed result) returned by `get_llm()`, so the Phase 3 gate is covered too | `domain/redaction.py`, `infrastructure/llm/redacting.py`, `infrastructure/llm/client.py` | unit: spaced / unspaced / lowercase IBANs, **wrapped IBANs** (decided 28 Nov: any whitespace incl. a single newline, and a Markdown table separator ` \| `, is allowed between IBAN groups, so a line- or cell-broken IBAN is redacted and caught by the fail-closed check; T72 wording amended in task 11), invalid checksum still redacted, two IBANs → `[IBAN_1]`/`[IBAN_2]`, restore in nested structured output and quotes, call blocked if one remains, images passed through unchanged; fake LLM never sees a real IBAN · integration: LangSmith run input shows placeholders (skipped without key) | ✅ |
| 3 | Classification (D-P4d) + grouping (T35, D-P4e) | `application/classify.py`, `domain/grouping.py`, `prompts/classify.txt` | unit: grouping table (merged, unknown in middle, one page); fake LLM → page rows saved | ✅ |
| 4 | Normalisers (D-P4i) | `domain/normalise.py` | unit: date formats, both money styles, country names/codes, IBAN spacing, bad input → None | ✅ |
| 5 | Extraction model + validation + confidence caps (P3, D-P4f/g/h) | `domain/extraction.py`, `domain/confidence_field.py` | unit: model from each schema; each validation failure; caps | ✅ |
| 6 | Extract use case: call → validate → retry failed fields once → normalise → save fields | `application/extract.py`, `prompts/extract.txt`, `prompts/retry.txt` | unit: fake LLM — clean, retry fixes, retry fails, null stays null, image pages sent as images (D-P4c2 cap) | ✅ |
| 7 | Assembly (D-P4k) + supplier category on the request | `domain/assembly.py` | unit: every finding rule; category from registration form; none when form missing | ✅ |
| 8 | `process_request`: files concurrent (D-P4j), steps (P5), end state (D-P4l) | `application/process_request.py`, `worker/tasks.py` | unit: one file fails, others finish; steps written · integration: request through the real DB | ✅ |
| 9 | Basic case page (P6) | `web/requests.py`, `templates/request.html` | unit: page renders fields, quotes, findings | ✅ |
| 10 | Phase exit test on the Phase 2 cases (live LLM, skipped without a key): case 6 → 2 documents; case 5 → failed + unsupported, request completes; fields compared loosely with `answers.yaml` (full accuracy script is Phase 9) | `tests/integration/test_extraction_e2e.py` | integration | ✅ |
| 11 | Decision-log rows (T71, T72 already logged; T72 regex amended: any whitespace / table separator between IBAN groups); T43 wording if D-P4j = A; m1-plan D-P4b resolved, Phase 4 links here; acceptance wording per D-P4k | `docs/*.md` | — | ✅ |

## Estimate

~5–5.25 h (M1 plan said 4.5 h; +30–45 min for IBAN redaction, task 3a). Deadline Sun 29 Nov 12:00; Phase 3 (~3 h) is still to be built first.

## Build notes (Sat 28 Nov)

- **Live result:** all five onboarding samples processed on the running stack with Claude —
  **108 / 108 fields match `answers.yaml`** (including IBANs read from the case 3 photo and the
  case 2 scan); case 6's PDF → registration form p.1 + insurance certificate p.2; case 5's
  corrupt PDF *failed* and `.docx` *unsupported*, with findings, and the request still assembled.
- **Redaction verified:** the fake LLM in the integration tests fails if it ever sees an IBAN;
  a live LangSmith trace shows `[IBAN_1]`, not the IBAN. Images still go to vision unredacted
  (known gap R49b / TQ12). One placeholder per IBAN per call; restored to the first spelling seen.
- **Answer-key fix (Phase 2 data):** `answers.yaml` held IBANs with spaces, but D-P4i normalises
  them without spaces; the answers builder now compacts IBAN / BIC values (regenerated offline;
  the attachments themselves are unchanged). Side note: the XLSX, scanned PDF and `.docx`
  renderers embed timestamps, so an offline re-run changes their bytes (content identical) —
  the committed files were kept.
- **Layout changes from the plan:** confidence caps live in `domain/extraction.py` (no separate
  `confidence_field.py`); the case page route is in `web/app.py` with `views.request_view`; the
  extraction prompt names the file. `requests.process_request` (stub) removed; the claim is
  `requests.claim_request`.
- **Finding severities** (not in the plan, my choice — see T79): no attachment / no registration
  form = compliance high; unreadable, unsupported, duplicate type, missing required value, page
  cap = data quality medium; unknown document = data quality low.
- **Tests:** `tests/test_extraction_units.py` (51), `tests/integration/test_extraction_flow.py`
  (7, answer-key fake LLM behind the real redaction), case page in `test_web_pages.py`,
  `tests/integration/test_extraction_e2e.py` (live, incl. the LangSmith check).
