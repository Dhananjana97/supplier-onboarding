# Supplier Onboarding Agent — Business Assumptions and Decisions

**Status:** Living document — updated whenever a business decision is made.

The assignment did not define a business case, so we defined one ourselves
(see [user-story.md](user-story.md)). This document records every business assumption and
decision behind it, so that reviewers can see *why* the system behaves as it does.

**Type:** **Decision** = agreed explicitly · **Assumption** = chosen to make the scenario concrete; can be changed.
Technical decisions live in [technical-decisions.md](technical-decisions.md).

---

## 1. Company and scope
| ID | Type | Assumption / decision | Reason |
|---|---|---|---|
| B1 | Decision | The scenario is **supplier onboarding** (not invoices, not tenders) | Invoices are excluded by the assignment; supplier onboarding has messy multi-document input and real policy checks |
| B2 | Assumption | The company is **Kestrel Components B.V.**, a fictional mid-sized Dutch manufacturer with ~300 active suppliers | Gives the scenario a realistic size and context |
| B3 | Assumption | Supplier categories: **raw materials, logistics, IT services, on-site contractors** | Different categories need different documents and insurance levels, which makes the policy check meaningful |
| B4 | Assumption | All companies, people, policy text and documents are fictional | No real or confidential data |

## 2. Intake
| ID | Type | Assumption / decision | Reason |
|---|---|---|---|
| B5 | Assumption | Suppliers send their onboarding pack by **email** to one shared address | Matches the assignment (email intake) and how many companies work today |
| B39 | Decision | **Gate:** the LLM decides whether every email is an onboarding request (onboarding / not onboarding / unsure → flagged); onboarding wording is only a hint to it, never the decision on its own (D-P3d, T120; until 29 Nov wording + an attachment decided without the LLM) | Words like "registration" or "onboarding" also appear in mail that is not supplier onboarding; unclear emails are never silently dropped |
| B40 | Decision | **R3 narrowed:** an email the gate calls *onboarding* but with nothing attached still becomes a request ("no attachment" finding added at assembly); an email with no attachment and no onboarding intent (e.g. a sales pitch) is *not onboarding* (D-P3f) | Matches what an officer would do; keeps spam out of the case list |
| B41 | Decision | **The officer is a fixed demo user** (`OFFICER_NAME`, default "Demo Officer"), no login; used on every decision row (D-P3i, resolves D-P7a) | No authentication needed for the demo; the decision log still records who decided |
| B42 | Decision | **Sensitive data (bank details, personal data) is never sent to the LLM** — the system is designed as production-ready, even though the sample data is fictional (B4). M1 redacts IBANs in text by regex (T71, T72, R49a); other personal data (email, phone, names — R49c) and images / scanned PDFs (R49b, TQ12) are known gaps for a later phase | Bank details and personal data must not leave the company to an outside model provider |
| B43 | Decision | **A bank-portal export (e.g. a CSV download) is not a bank confirmation letter** in the sense of Policy §3 ("issued by the supplier's bank"); the verification agent's medium finding on it stands, so such a case goes to Needs attention. Enforced in code since 28 Nov by the `bank_letter_format` check (T97), because the agent didn't flag it in every run. Decided 28 Nov after the live agent flagged case 6 | What a careful officer would do; no policy or code change needed |
| B6 | Decision | **One email = one onboarding request (case)** | Simple, traceable unit of work |
| B7 | Assumption | An onboarding pack contains three documents: **registration form, insurance certificate, bank confirmation letter** | The minimum set a buyer needs to trust, insure against and pay a supplier |
| B8 | Decision | MVP accepts **text PDF, scanned PDF, XLSX, CSV, PNG and JPG**; other formats are recorded as "unsupported" and flagged | Covers the formats suppliers most often send (office files, exports, phone photos); scope fits the time available |
| B8a | Decision | **Any document type can arrive in any accepted format** (e.g. a registration form, insurance certificate or bank letter as CSV, XLSX, PDF or image); the type is always decided from the content | Suppliers send whatever their own systems export; the system must not depend on format to know what a document is |
| B31 | Decision | An email that is **not an onboarding request** is kept: its email record gets the status *not onboarding* and the **reason**, and no onboarding request is created | Nothing disappears silently; a reviewer can see why an email was skipped |
| B32 | Decision | When the system is **unsure** whether an email is an onboarding request, the email is **flagged for a human** with the reason. A flagged email **goes no further** until the officer marks it **"onboarding"** (the request is created and the pipeline runs) or **"not onboarding"** (with a note) | A wrong guess either way is costly: a missed supplier or a junk case |

## 3. Policy
| ID | Type | Assumption / decision | Reason |
|---|---|---|---|
| B9 | Assumption | Kestrel has a written **Supplier Onboarding Policy** that the system checks against | Gives the RAG step real rules to cite |
| B10 | Assumption | **On-site contractors** need at least **€2,500,000** liability cover (Policy §4.2); other categories have lower minimums set in the policy | On-site work carries the highest accident risk |
| B11 | Assumption | Exceptions to the policy need the **procurement manager's approval** (Policy §4.4) | Keeps accountability with the policy owner |
| B12 | Assumption | Insurance must be valid **today and at least 30 days ahead** | Avoids onboarding a supplier whose cover lapses almost immediately |
| B13 | Assumption | ~~Some countries are on a **restricted list** in the policy~~ — **Superseded by B37** (no restricted-country rule) | Gives a clear high-risk rule |
| B36 | Decision | **All three documents are mandatory for every category** (registration form, insurance certificate, bank letter; Policy §3) | Keeps the policy simple; one rule for every supplier |
| B37 | Decision | **Two cover tiers:** EUR 2,500,000 for on-site contractors, EUR 1,000,000 for all other categories (Policy §4.2). **No restricted-country rule** | Simplest policy that still exercises the cover check; the scenario is ours, not the assignment's (Phase 2 guiding rule) |
| B38 | Decision | **Sample set: 6 cases** — clean IT supplier (Fast-track), messy cleaning contractor (Needs attention), existing supplier with new IBAN (High risk), not onboarding, bad files (Needs attention), merged PDF (Needs attention: its bank details are a portal CSV export, B43). Cases 7–9 (unclear email, two insurance certificates, missing registration form) are a stretch goal | Covers every accepted format, all three queues and the not-onboarding path with the fewest cases |

## 4. Decisions on a case
| ID | Type | Assumption / decision | Reason |
|---|---|---|---|
| B14 | Decision | **The final approval to onboard a supplier always comes from a human.** There is no auto-onboarding and no setting to enable it | Accountability stays with the procurement team |
| B15 | Decision | The system never approves or rejects on its own; it **prepares, verifies and prioritises** | Same as above; the system is an assistant |
| B16 | Decision | Every case lands in one queue: **Fast-track** ("Verified – awaiting sign-off"), **Needs attention** or **High risk** | Reviewers handle clean cases quickly and spend time on hard ones |
| B17 | Decision | **Changed bank details** for an existing supplier and **possible duplicate suppliers** always go to High risk, whatever the model says (restricted countries dropped, B37) | Bank-detail fraud is the most damaging failure |
| B18 | Decision | A supplier is **never approved while a mandatory document is missing** | Policy compliance |
| B18a | Decision | Every finding is labelled with a **risk category**, so the reviewer sees *what kind* of risk it is | Common supplier-risk categories in procurement practice; makes queue reasons easy to scan |
| B18b | Assumption | Risk categories used: **Compliance** (missing document, insurance below minimum or expired, policy breach) · **Financial & fraud** (bank-detail change, account holder mismatch) · **Duplicate supplier** (already exists under another name) · **Data quality** (unreadable file, low-confidence or conflicting values) | Covers every finding the MVP can produce; financial health, operational, supply-disruption and ethics risks are out of scope |
| B33 | Decision | When **two documents of the same type** arrive (e.g. two insurance certificates), **both are kept and shown**; a "duplicate document type" finding (Data quality) sends the case to Needs attention and the officer decides which applies | The system does not choose between documents on the supplier's behalf |
| B34 | Decision | When the **registration form is missing**, the supplier category is **unknown**: a "registration form missing" finding (Compliance) is raised, checks that need the category (mandatory documents, minimum cover) are **skipped and listed as skipped**, and the case goes to Needs attention | No guessing of the category; the officer sees exactly what could not be checked (and will normally reject, B22) |
| B35 | Decision | In the MVP, **"correct" only saves the fixed value** (the original extracted value is kept, with who, when and why); checks, agent and queue are **not** re-run. The officer then approves or rejects. Re-running checks and the agent after a correction is planned for M3 | Workable MVP first; correcting is never a decision, the officer still decides |
| B19 | Decision | Reviewers can **approve, correct fields, or reject with a note**; every decision is recorded | Human control and audit trail |

## 4a. Confidence
| ID | Type | Assumption / decision | Reason |
|---|---|---|---|
| B25 | Decision | The **compliance decision** (supplier documents checked against the company policy and supplier list) has a **confidence level — High or Low** — with a score and the **reasons** that lowered it | Guides the workflow; the reviewer sees *why*, not just a number |
| B26 | Decision | **High confidence → the case continues** to Fast-track ("Verified – awaiting sign-off"). **Low confidence → the case is flagged for human feedback** (Needs attention), with the reasons. Either way a human gives the final approval (B14) | Matches the assignment: clean, high-confidence results are stored; anything the agent isn't sure about is flagged for human review |
| B26a | Decision | **High confidence = score ≥ 90 out of 100.** This starting value is recalibrated on the accuracy test set: the threshold is set so that no wrongly extracted test case would have been marked High. **Checked 28 Nov ([accuracy report](accuracy-report.md)): 90 holds** — 108/108 fields correct, no case with a wrong critical field, so no change is proposed (test set is small) | A measured threshold, not a guess |
| B27–B30 | Superseded | *(Auto-onboarding setting, revoke, config switch, random re-check — dropped on 2026-11-27 when B14 was changed to "final approval always human")* | — |

## 5. Rejection and resubmission
| ID | Type | Assumption / decision | Reason |
|---|---|---|---|
| B20 | Decision | **A rejected request is closed for good.** To try again, the supplier must **send all documents again**, and this is treated as a **new onboarding request** (new case) | Keeps each case complete and self-contained; no partial merging of documents across emails |
| B21 | Decision | In the MVP, the reviewer tells the supplier about a rejection **manually** (their own email); a drafted email from the system comes later | Keeps MVP scope small |

| B22 | Decision | When mandatory documents are **missing**, the only path is **reject**; the supplier resubmits everything as a new request (B20). There is **no "Waiting for supplier" status** and replies are never added to an existing case | One complete pack per case; no merging logic |
| B23 | Decision | A new request **does not link** to the same supplier's earlier rejected requests | Each request stands on its own |
| B24 | Decision | Reviewers **cannot upload documents** to a case; all documents come from the supplier's email | Every document has a traceable source; the supplier stays responsible for its pack |

## 6. Open business questions
None at the moment.
