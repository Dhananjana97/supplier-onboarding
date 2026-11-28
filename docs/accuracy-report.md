# Extraction accuracy report

Generated 2026-11-28 11:22 UTC by `python -m onboarding.eval accuracy` (record). Models: gate `claude-haiku-5-5`, classify `claude-haiku-5-5`, extract `claude-sonnet-5-5`, agent `claude-opus-5-5`; embeddings `text-embedding-3-small`. Answer key: `sample_data/answers.yaml`.

Correct = the normalised value equals the answer (text ignoring case and spacing; dates ISO; money amount and currency; country ISO-2; IBAN / BIC without spaces). **Missed** = the answer has a value but nothing was extracted. **Invented** = a value was extracted where the document has none.

> The test set is small — 5 onboarding cases, 108 fields. Enough to show the method and catch regressions, not to calibrate a threshold with confidence.

## Overall

| Fields | Correct | Wrong | Missed | Invented | Accuracy |
|---|---|---|---|---|---|
| 108 | 108 | 0 | 0 | 0 | **100.0%** |

## By source format

| Format | Fields | Correct | Wrong | Missed | Invented | Accuracy |
|---|---|---|---|---|---|---|
| csv | 5 | 5 | 0 | 0 | 0 | 100.0% |
| photo | 12 | 12 | 0 | 0 | 0 | 100.0% |
| scanned_pdf | 12 | 12 | 0 | 0 | 0 | 100.0% |
| text_pdf | 67 | 67 | 0 | 0 | 0 | 100.0% |
| xlsx | 12 | 12 | 0 | 0 | 0 | 100.0% |

## By document type

| Document type | Fields | Correct | Wrong | Missed | Invented | Accuracy |
|---|---|---|---|---|---|---|
| bank_letter | 20 | 20 | 0 | 0 | 0 | 100.0% |
| insurance_certificate | 28 | 28 | 0 | 0 | 0 | 100.0% |
| registration_form | 60 | 60 | 0 | 0 | 0 | 100.0% |

## By confidence (fields with a value)

| Field confidence | Fields | Correct | Wrong | Missed | Invented | Accuracy |
|---|---|---|---|---|---|---|
| < 0.70 | 2 | 2 | 0 | 0 | 0 | 100.0% |
| ≥ 0.90 | 101 | 101 | 0 | 0 | 0 | 100.0% |

## By field

| Field | Fields | Correct | Wrong | Missed | Invented | Accuracy |
|---|---|---|---|---|---|---|
| bank_letter.account_holder | 4 | 4 | 0 | 0 | 0 | 100.0% |
| bank_letter.bank_name | 4 | 4 | 0 | 0 | 0 | 100.0% |
| bank_letter.bic | 4 | 4 | 0 | 0 | 0 | 100.0% |
| bank_letter.iban | 4 | 4 | 0 | 0 | 0 | 100.0% |
| bank_letter.letter_date | 4 | 4 | 0 | 0 | 0 | 100.0% |
| insurance_certificate.cover_amount | 4 | 4 | 0 | 0 | 0 | 100.0% |
| insurance_certificate.coverage_type | 4 | 4 | 0 | 0 | 0 | 100.0% |
| insurance_certificate.insured_name | 4 | 4 | 0 | 0 | 0 | 100.0% |
| insurance_certificate.insurer_name | 4 | 4 | 0 | 0 | 0 | 100.0% |
| insurance_certificate.policy_number | 4 | 4 | 0 | 0 | 0 | 100.0% |
| insurance_certificate.valid_from | 4 | 4 | 0 | 0 | 0 | 100.0% |
| insurance_certificate.valid_until | 4 | 4 | 0 | 0 | 0 | 100.0% |
| registration_form.company_name | 5 | 5 | 0 | 0 | 0 | 100.0% |
| registration_form.contact_email | 5 | 5 | 0 | 0 | 0 | 100.0% |
| registration_form.contact_name | 5 | 5 | 0 | 0 | 0 | 100.0% |
| registration_form.contact_phone | 5 | 5 | 0 | 0 | 0 | 100.0% |
| registration_form.country | 5 | 5 | 0 | 0 | 0 | 100.0% |
| registration_form.iban | 5 | 5 | 0 | 0 | 0 | 100.0% |
| registration_form.registered_address | 5 | 5 | 0 | 0 | 0 | 100.0% |
| registration_form.registration_number | 5 | 5 | 0 | 0 | 0 | 100.0% |
| registration_form.signed_date | 5 | 5 | 0 | 0 | 0 | 100.0% |
| registration_form.supplier_category | 5 | 5 | 0 | 0 | 0 | 100.0% |
| registration_form.trading_name | 5 | 5 | 0 | 0 | 0 | 100.0% |
| registration_form.vat_number | 5 | 5 | 0 | 0 | 0 | 100.0% |

## Every error

None.

## Cases: routing, confidence threshold, cost

| Case | Email status | Queue (expected) | Confidence | Critical field wrong | LLM calls | Slowest step |
|---|---|---|---|---|---|---|
| 01-clean-it-services | ✅ onboarding | ✅ fast_track (fast_track) | 100 | no | 10 | agent (17.4 s) |
| 02-messy-cleaning-contractor | ✅ onboarding | ✅ needs_attention (needs_attention) | 15 | no | 8 | agent (17.6 s) |
| 03-existing-supplier-new-iban | ✅ onboarding | ✅ high_risk (high_risk) | 0 | no | 7 | agent (19.5 s) |
| 04-not-onboarding | ✅ not_onboarding | ✅ — (—) | — | no | 1 | — |
| 05-bad-files | ✅ onboarding | ✅ needs_attention (needs_attention) | 20 | no | 10 | agent (18.2 s) |
| 06-merged-pdf | ✅ onboarding | ✅ needs_attention (needs_attention) | 75 | no | 9 | agent (20.3 s) |

**High-confidence threshold (90):** holds — no case with a wrong critical field scored at or above it.
