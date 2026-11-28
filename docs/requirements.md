# Supplier Onboarding Agent — Requirements

**Status:** DRAFT — awaiting approval.
Based on [user-story.md](user-story.md). Milestones as in [master-plan.md](master-plan.md).

Milestone tags: **M1** MVP · **M1.1** Celery workers · **M2** Hybrid OCR · **M3** Robustness and memory · **Later** parking lot (decide later).

---

## 1. Intake
| ID | Requirement | Stories | Milestone |
|---|---|---|---|
| R1 | Receive an email with attachments as an `.eml` file | US-1 | M1 |
| R6 | IMAP polling for a real mailbox, feeding the same email processing | US-1 | Built 28 Nov (Gmail over IMAP, T110) |
| R2 | Each email creates one onboarding case, with the email and attachments stored | US-2 | M1 |
| R3 | An email the gate calls *onboarding* but with no attachment becomes a case; a "no attachment" finding is added when the request is assembled (B40). An email with no attachment and no onboarding intent is *not onboarding* | US-11 | M1 |
| R4 | Corrupt, password-protected or unsupported files are recorded with the reason; the case is never dropped | US-11 | M1 |
| R5 | The same email (Message-ID) is processed only once | US-2 | M1.1 |

## 2. File reading
| ID | Requirement | Stories | Milestone |
|---|---|---|---|
| R7 | Text-based PDFs are read with pymupdf4llm and converted to Markdown for the LLM | US-1 | M1 |
| R8 | XLSX files are read with openpyxl and CSV files with Python's csv module, both converted to Markdown tables | US-1 | M1 |
| R9 | PNG and JPG images and scanned PDFs (pages without a text layer) are read with LLM vision | US-1 | M1 |
| R10 | Local OCR runs alongside LLM vision; critical values (IBAN, VAT number, dates, amounts) are compared, and disagreement lowers confidence | US-5, US-15 | M2 |
| R11 | Vision-only, OCR + LLM and hybrid are measured on the test set | US-15 | M2 |
| R12 | Extraction runs in a subprocess behind a feature flag; on timeout the subprocess is killed and memory reclaimed | — | M3 |
| R13 | Large files are streamed to temp files and processed in page batches, never fully loaded into memory; size limits apply | — | M3 |
| R14 | Other file types (e.g. DOCX) | US-1 | Later |

## 3. Document classification and extraction
| ID | Requirement | Stories | Milestone |
|---|---|---|---|
| R15 | Each page is classified from its content as registration form, insurance certificate, bank letter or unknown (separate LLM call, with confidence and reason); neighbouring pages of the same type form one document, so a merged PDF yields several documents | US-4 | M1 |
| R15a | Two documents of the same type are both kept and flagged; a missing registration form makes the category unknown and the category-dependent checks are listed as skipped | US-5, US-6 | M1 |
| R16 | Unknown documents are listed on the case, not guessed | US-5 | M1 |
| R17 | Each document type has a fixed JSON schema | US-4 | M1 |
| R18 | Every extracted field has a value, a confidence and a source quote | US-4 | M1 |
| R19 | Fields not found are `null`, never invented | US-5 | M1 |
| R20 | Dates, currencies, country codes and IBANs are normalised | US-4 | M1 |
| R21 | Extraction is one structured LLM call per document; plain-code validation then sends only failed fields back for one retry (validate-and-retry) | US-5 | M1 |

## 4. Checks (plain code)
| ID | Requirement | Stories | Milestone |
|---|---|---|---|
| R22 | All mandatory documents are present (all three for every category, B36) | US-6 | M1 |
| R23 | IBAN checksum is valid | US-16 | M1 |
| R24 | Insurance is valid today and at least 30 days ahead | US-6 | M1 |
| R25 | Company name matches across documents: account holder on the bank letter and insured name on the certificate equal the registration form's company name (registration number is matched against the supplier list in Phase 6, D-P5g) | US-16 | M1 |

## 5. Knowledge base and verification agent
| ID | Requirement | Stories | Milestone |
|---|---|---|---|
| R26 | The Supplier Onboarding Policy (split by section) and the supplier list are stored in pgvector with OpenAI embeddings (T91; was Voyage) | US-6, US-7 | M1 |
| R27 | A verification agent (LangGraph) uses tools to search the policy and the supplier list | US-6, US-7 | M1 |
| R28 | The agent checks the case against the policy rules for the supplier's category | US-6 | M1 |
| R29 | The agent detects an existing supplier, even under a slightly different name | US-7 | M1 |
| R30 | The agent detects bank details that differ from those held for an existing supplier | US-7, US-16 | M1 |
| R31 | Every finding cites its policy section or supplier record | US-6, US-14 | M1 |
| R31a | Every finding carries a risk category: Compliance, Financial & fraud, Duplicate supplier or Data quality | US-6, US-13 | M1 |
| R32 | Tools are registered in a tool registry; a new tool is one module, with no change to the agent | — | M1 |
| R33 | "Extend with one tool" demo (e.g. VIES VAT validation) | — | Later (required before recording) |

## 6. Routing
| ID | Requirement | Stories | Milestone |
|---|---|---|---|
| R34 | Each case ends in one queue: **Fast-track** ("Verified – awaiting sign-off"), **Needs attention** or **High risk** | US-8 | M1 |
| R35 | Fast-track cases are stored automatically as verified, but are not onboarded until a human approves | US-8, US-12 | M1 |
| R36 | Bank-detail changes and possible duplicates always go to High risk, enforced in code whatever the model says | US-13, US-16 | M1 |
| R37 | The system never approves or rejects a supplier on its own | US-9, US-12 | M1 |
| R37a | The compliance decision gets a confidence level (High / Low), a score and the reasons that lowered it, **calculated in code** from measurable signals | US-8a, US-12a | M1 |
| R37b | High confidence → Fast-track; Low confidence → Needs attention, flagged for human feedback with the reasons | US-12a | M1 |

## 7. User interface (FastAPI + Jinja + HTMX + SSE)
| ID | Requirement | Stories | Milestone |
|---|---|---|---|
| R38 | Inbox page lists all cases with their live status, queue and confidence level | US-2, US-8 | M1 |
| R39 | Live pipeline view shows each step as it runs, with its output | US-3 | M1 |
| R40 | Case page shows extracted fields with source quotes, check results, cited findings grouped by risk category, and the suggested queue | US-4, US-6 | M1 |
| R41 | Reviewer can approve, correct fields or reject (with a note); approval adds the supplier to the supplier list. In the MVP a correction only saves the value (B35) | US-9 | M1 |
| R41a | After a correction, checks, agent, confidence and routing re-run on the corrected values | US-9 | M3 |
| R42 | Every reviewer decision is recorded with who, when and why | US-14 | M1 |
| R43 | Case chat: the reviewer asks questions about the case; the agent answers using the same tools, with citations | US-10 | M1 |
| R44 | Drafted "missing information" email to the supplier | US-11 | Later |

## 8. Traceability and accuracy
| ID | Requirement | Stories | Milestone |
|---|---|---|---|
| R45 | Every LLM and agent run is traced in LangSmith; the case page links to its trace | US-3, US-14 | M1 |
| R46 | The case stores each pipeline step, its result and timing | US-14 | M1 |
| R47 | A test set with known answers, and a script that reports per-field extraction accuracy | US-15 | M1 |
| R48 | Token use and cost are recorded per case | US-14 | M3 |
| R49 | IBANs and personal data are masked in logs | US-16 | M3 |
| R49a | IBANs in text content are redacted by regex before any LLM call, embedding query or trace; a call still holding an IBAN is blocked (T71, T72) | US-16 | M1 |
| R49c | Other personal data in text (email addresses, phone numbers, names) is not sent to the LLM (T72 gap) | US-16 | Later |
| R49b | Sensitive data in images and scanned PDFs is not sent to the LLM (T71 gap, TQ12) | US-16 | Later |

## 9. Reliability and scale
| ID | Requirement | Stories | Milestone |
|---|---|---|---|
| R50 | The pipeline runs in Celery workers with RabbitMQ as the broker; intake only saves the email and sends a message | US-2 | M1 |
| R51 | Separate queues for the gate and extraction, each with its own number of workers | US-2 | M1.1 |
| R51a | Each file runs as its own task with a join step; queue messages go through a transactional outbox | US-2 | M2 |
| R51b | Work stuck after a worker crash is detected and restarted | US-2 | M3 |
| R52 | A burst of emails is processed without failure | US-2 | M1.1 |
| R53 | Failed LLM calls retry with backoff, then fall back to another model | US-2 | M3 |
| R54 | A case that keeps failing goes to Needs attention with the reason, never lost | US-2, US-11 | M3 |

## 10. Platform and delivery
| ID | Requirement | Stories | Milestone |
|---|---|---|---|
| R55 | Runs locally with one Docker Compose command (app, Celery worker, RabbitMQ, Postgres/pgvector) | — | M1 |
| R56 | LLM provider and model are set by config; Anthropic by default | — | M1 |
| R57 | Python 3.13, managed with uv | — | M1 |
| R58 | Generated sample data: policy, supplier list, and the documents for the 3 demo scenarios plus edge cases | — | M1 |
| R59 | Automated tests for checks, tools, routing and the pipeline (with recorded LLM responses) | — | M1 |
| R60 | README: architecture, how to run, decisions and trade-offs, limitations, roadmap | — | Ship |
| R61 | Public GitHub repo with no secrets and no employer code | — | Ship |
| R62 | Screen recording: solution walkthrough and the 3 demo scenarios running | — | Ship |
