# M1 · Phase 2 — Sample data

**Status:** ✅ Complete — signed off Sat 28 Nov 2026. Plan approved Sat 28 Nov 2026, including
proposals P1–P7 and the knock-on doc changes. Tasks 1–9 done; exit test passes.
Part of [m1-plan.md](../m1-plan.md). Decisions: [technical-decisions.md](../technical-decisions.md) ·
[business-assumptions.md](../business-assumptions.md).

## Goal

A fixed, committed set of fictional input data that the system is tested and demoed against, as
if real suppliers had sent it: the Supplier Onboarding Policy, the existing supplier list, six
`.eml` files with their attachments, and an answers file with the correct value of every field.

**Guiding rule:** keep the business side as simple as possible. The scenario is ours, not the
assignment's; the data only has to exercise what the task file asks for (email intake, messy
files, extraction, RAG validation, confidence routing, human review).

## Acceptance criteria

Phase 2 is complete when every box is ticked.

**Exit test**
- [x] `uv run python -m sample_data.generator` has been run once and its output is committed
- [x] Every sample file opens with a standard library (PDF, XLSX, CSV, PNG, JPG) — except the
  intentionally corrupt PDF, which must fail to open
- [x] Every `.eml` parses with Python's `email` package and has exactly the expected attachments
- [x] Every field value in `answers.yaml` appears in its document (text check for PDF / XLSX / CSV;
  checked on the generated text before rendering for scans and photos)
- [x] `answers.yaml` covers every document in every case
- [x] `src/onboarding` never imports `sample_data` (architecture test)
- [x] `uv run pytest` and `uv run pytest -m integration` are green

**Sign-off**
- [x] Generated files reviewed by eye (task 7) — previews checked; two fixes made (see below)
- [x] Decision-log rows added (T60–T63, B36–B38) and knock-on doc changes made (task 9)
- [x] Demo shown and approved (Sat 28 Nov)
- [x] Committed and pushed; phase marked ✅ in [m1-plan.md](../m1-plan.md)

## Decisions settled for this phase

| ID | Decision | Log entry to add |
|---|---|---|
| D-P2a | Documents are made by **Python rendering scripts**; **Claude writes the document wording** (varied per supplier) from a facts file; the facts file is the single source of truth for the answers | Technical (new T-row) |
| — | **Generate once, commit everything** (documents, `.eml`, answers). Tests and the demo never call the generator or need an API key | Technical (new T-row) |
| — | Generator and data live in **the same repo, in their own folder `sample_data/`**, never imported by the system | Technical (new T-row) |
| D-P4a | **Field list per document type approved** (below); written in Phase 2 as the T57 YAML files so the generator, the answers file and Phase 4 extraction share one source | Technical (resolve D-P4a) |
| — | Policy: **all three documents mandatory for every category** | Business (new B-row) |
| — | Policy: **two cover tiers** — €2,500,000 on-site contractors (§4.2), €1,000,000 all others — and **no restricted-country rule** | Business (new B-row; changes listed below) |
| — | Sample set: **6 cases** (below). Cases 7–9 are a stretch goal if time allows | Business / m1-plan |

### Knock-on changes to existing docs (approved — made in task 9)

Dropping the restricted-country rule touches:
- **B13** (restricted list) → Superseded.
- **B17**, **R36**, **US-13** → remove "restricted country"; High risk triggers become bank-detail
  change and possible duplicate.
- **B18b** → remove the *Geopolitical* risk category.
- **m1-plan.md** Phase 2 section → the 6 cases instead of the old edge-case list; Phase 6 routing
  rules lose the country rule; D-P2a and D-P4a marked resolved.
- **user-story.md** §6 edge cases → match cases 4–6.

## Field list (D-P4a, approved)

*Required* = missing → "missing value" finding (Data quality), never guessed. *Critical* = used by
a check or routing rule; low confidence lowers the case confidence (T23). Every value also carries
confidence + source quote (R18).

**Registration form:** `company_name` (req, crit) · `trading_name` · `registration_number` (req,
crit) · `vat_number` (req, crit) · `country` ISO-2 (req, crit) · `registered_address` (req) ·
`supplier_category` raw_materials | logistics | it_services | on_site_contractors (req, crit) ·
`contact_name` (req) · `contact_email` (req) · `contact_phone` · `iban` (crit) · `signed_date`.

**Insurance certificate:** `insured_name` (req, crit) · `insurer_name` (req) · `policy_number`
(req) · `coverage_type` (req) · `cover_amount` money (req, crit) · `valid_from` (req, crit) ·
`valid_until` (req, crit).

**Bank confirmation letter:** `account_holder` (req, crit) · `iban` (req, crit) · `bic` ·
`bank_name` (req) · `letter_date` (req).

## Sample cases

| # | Email | Attachments (format) | Expected result |
|---|---|---|---|
| 1 | New IT-services supplier, clean pack | Registration form (XLSX), insurance (text PDF), bank letter (text PDF) | **Fast-track** |
| 2 | New on-site cleaning contractor, messy pack | Registration form (scanned PDF), insurance (phone-photo PNG) with €1,000,000 cover; **no bank letter** | **Needs attention** — cover below §4.2, bank letter missing |
| 3 | Existing supplier under a slightly different name, new IBAN | Registration form (text PDF), bank letter (JPG) | **High risk** — possible duplicate + bank-detail change |
| 4 | Not onboarding (sales pitch) | none | Email **not onboarding** + reason; no case |
| 5 | Onboarding pack with bad files | Registration form (text PDF), insurance (text PDF), bank letter (text PDF), **corrupt PDF**, **.docx** | **Needs attention** — two "file could not be read" findings |
| 6 | Pack with a merged PDF | **One PDF = registration form + insurance certificate**, bank letter (CSV) | 2 documents found in the PDF; ~~Fast-track~~ **Needs attention** — the CSV export is not a bank letter (changed 28 Nov, B43) |

All accepted formats are covered (XLSX, text PDF, scanned PDF, PNG, JPG, CSV), plus corrupt and
unsupported files, all three queues and the not-onboarding path.

**Stretch (only if time allows):** 7 unclear email (B32) · 8 two insurance certificates (B33) ·
9 missing registration form (B34).

## Proposals in this plan — approved 28 Nov

All seven were approved as written (left-hand column):

| # | Proposal | Alternative |
|---|---|---|
| P1 | Insurance dates far in the future (valid until 2028-12-31) so the frozen files stay valid; the "valid today + 30 days" check takes *today* as a parameter so tests can fix it | Dates relative to the generation day (files expire later) |
| P2 | Supplier list: **~30 records** (as in the M1 plan) as `suppliers.csv`; one of them is the case-3 supplier with its original IBAN; case 1, 2, 5, 6 suppliers are not in the list | ~10 records (simpler, but the duplicate search is less convincing) |
| P3 | Policy as one Markdown file with numbered sections (§1 scope, §2 categories, §3 mandatory documents, §4.1 insurance validity, §4.2 minimum cover, §4.3 bank details, §4.4 exceptions, §5 duplicate suppliers) | Also render it as a PDF (looks more real; nothing reads it) |
| P4 | Generator text model: `claude-sonnet-5-5`, called with the Anthropic SDK directly (the generator does not use the system's LLM wrapper) | Reuse the system wrapper (breaks "never imports" in the other direction only — allowed, but couples them) |
| P5 | Generator dependencies (`reportlab`, `pillow`, `pyyaml`, `python-docx`) in a separate uv dependency group `samples`, so the app image doesn't carry them | Main dependencies |
| P6 | "Scan" / "photo" look: rendered page → slight rotation (1–3°), grey background, noise, blur, JPEG artefacts; fixed random seed | Plain rendered image (too clean to be a fair vision test) |
| P7 | Case 4 has no attachment; case 6 bank letter as CSV; case 6 lands in Fast-track (changed 28 Nov: Needs attention, B43) | Other formats / outcomes |

## Layout

```
config/document_types/            # T57 schemas (D-P4a field list) — read by system AND generator
  registration_form.yaml
  insurance_certificate.yaml
  bank_letter.yaml
sample_data/
  generator/                      # never imported by src/onboarding
    __main__.py                   # runs all steps
    facts.yaml                    # ground truth: suppliers, cases, documents, formats, quirks
    write_text.py                 # Claude writes wording from facts; verifies every value is present
    render_pdf.py · render_image.py · render_office.py (XLSX, CSV, .docx)
    build_eml.py · build_answers.py · build_kb.py
    text/                         # Claude-written wording, committed (rendering is re-runnable without the API)
  policy/supplier-onboarding-policy.md
  suppliers.csv
  cases/<NN-name>/                # each case's attachments as plain files (reader unit tests use these)
  emails/<NN-name>.eml            # what gets dropped in data/inbox/
  answers.yaml                    # expected value of every field, per case and document; expected queue
```

## Tasks

| # | Task | Files | Tests | Status |
|---|---|---|---|---|
| 1 | Document-type YAML files with the D-P4a field list | `config/document_types/*.yaml` | unit: each file loads; field names unique; required/critical flags present | ✅ |
| 2 | Facts file: 6 cases, their suppliers, documents, formats, deliberate quirks (low cover, missing letter, name variant, new IBAN, corrupt file); valid IBAN checksums | `sample_data/generator/facts.yaml` | unit: every IBAN checksum valid; every document's fields match its YAML schema | ✅ |
| 3 | Policy text (P3) and supplier list (P2) | `sample_data/policy/…md`, `sample_data/suppliers.csv`, `build_kb.py` | unit: policy has every § cited by later phases; case-3 supplier present with old IBAN; case 1/2/5/6 suppliers absent | ✅ |
| 4 | Claude wording step + verification (every fact value present; retry otherwise); output saved to `text/` | `write_text.py`, `text/*.json` | unit (fake LLM): missing value triggers retry; verified text saved | ✅ |
| 5 | Renderers: text PDF, scanned PDF, XLSX, CSV, PNG/JPG photo (P6), merged PDF, corrupt PDF, .docx | `render_*.py` | unit: each output opens (corrupt one must fail); text formats contain every fact value | ✅ |
| 6 | `.eml` builder (sender, subject, body, Message-ID, attachments) and answers builder | `build_eml.py`, `build_answers.py` | unit: every `.eml` parses with the right attachment names/types; answers cover every document | ✅ |
| 7 | Run the generator once; review the files by eye; commit | `sample_data/**` | full exit test above | ✅ |
| 8 | Architecture test: `src/onboarding` never imports `sample_data` | `tests/test_architecture.py` | unit | ✅ |
| 9 | Doc updates after approval (knock-on changes above, decision-log rows) | `docs/*.md` | — | ✅ |

## Estimate

~2.5 h (as in the M1 plan). Tasks 1–3 and 8 do not depend on Phase 1 finishing and can start now.

## Build notes (Sat 28 Nov)

- **Review fixes:** the first generation leaked the scenario into the documents (a bank letter
  said the holder "may be known to you under a slightly different name"; the merged form said
  the certificate follows) because the prompt carried the case summary. The prompt now gives no
  scenario context and forbids hints; long labels no longer overlap values on scans and photos.
- **Category value:** `on_site_contractors` (the domain value), not `onsite_contractor`.
- **Risk categories:** dropping Geopolitical (B37) also removed it from the `RiskCategory` enum;
  stored as text, so no migration.
- **Dependencies:** PyYAML is a main dependency (T63); the generator libraries are in the
  `samples` group, installed locally by default and left out of the app image (T62).
- **Tests:** `tests/test_document_schema.py` (10), `tests/test_sample_generator.py` (22, fake
  Claude client), `tests/test_sample_data.py` (exit test on the committed files, 21),
  architecture rule `src/onboarding` never imports `sample_data`.
