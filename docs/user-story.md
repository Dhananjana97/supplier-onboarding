# Supplier Onboarding Agent — User Story

**Status:** DRAFT — awaiting approval.
All companies, people and data in this document are fictional.

---

## 1. The business

**Kestrel Components B.V.** is a mid-sized manufacturer of industrial parts in the Netherlands.
It works with about 300 active suppliers: raw materials, logistics, IT services and on-site
contractors (cleaning, maintenance, installation).

Before anyone at Kestrel can place an order with a new supplier, the supplier must be
**onboarded**: its documents checked against Kestrel's *Supplier Onboarding Policy* and the
supplier added to the supplier list.

## 2. How it works today

1. A buyer finds a new supplier and asks them to email their onboarding pack to
   `suppliers@kestrel.example`.
2. The supplier sends an email with attachments: a filled-in registration form (often
   Kestrel's Excel template, sometimes a PDF or a phone photo), an insurance certificate and
   a bank confirmation letter.
3. A procurement officer opens each email, reads every document, retypes the data into the
   supplier list, and checks it against the policy by hand.
4. Missing or wrong documents mean a back-and-forth by email. The case sits in someone's inbox.

**The pain**

- **Slow:** 5–10 working days per supplier; urgent orders wait.
- **Errors:** expired insurance, cover below the policy minimum, and the same supplier
  registered twice under slightly different names ("Acme B.V." vs "ACME Holding BV").
- **Fraud risk:** "please update our bank details" emails are a common attack. Today a changed
  IBAN can slip through if the officer doesn't notice it is an existing supplier.
- **No audit trail:** nobody can say later who checked what, or why a supplier was approved.

## 3. People involved

| Person | Role | What they need |
|---|---|---|
| **Supplier contact** | Sends the onboarding pack by email | A simple way to send documents; quick, clear answers on what's missing |
| **Procurement officer** (main user) | Reviews and signs off new suppliers | Pre-checked cases with evidence, so they decide in minutes, not hours |
| **Procurement manager** | Owns the Supplier Onboarding Policy | Every supplier checked against the policy, the same way, every time; an audit trail |
| **Finance** | Pays suppliers | Bank details that are verified, and never changed without a human check |

## 4. The story

> *Monday, 09:12.* A new cleaning contractor, **Brightside Facility Services**, emails their
> onboarding pack to `suppliers@kestrel.example`: the registration form as an Excel file, the
> insurance certificate as a PDF, and a bank letter as a phone photo.
>
> Within a minute the case appears in the **Inbox**. The procurement officer, **Sam**, opens the
> **live pipeline view** and watches the steps complete: files read, three documents
> recognised, fields extracted, checks run, policy and supplier list consulted.
>
> The case lands in **Needs attention**. The reason, labelled *Compliance*, in plain words: *"Liability cover is
> €1,000,000; Policy §4.2 requires at least €2,500,000 for on-site contractors."* Next to it, the
> exact line from the insurance certificate the number was read from.
>
> Sam isn't sure whether the policy allows an exception, so they ask in the **case chat**:
> *"Can we accept lower cover if the contract is short?"* The agent answers from the policy,
> citing §4.4 (exceptions need the procurement manager's approval).
>
> Sam rejects the case for now with the note *"Ask for updated insurance."* Later that day,
> Brightside sends a new certificate. The new case arrives in **Fast-track** —
> *"Verified – awaiting sign-off"*. Sam checks the summary and approves it with one click.
> Brightside is now on the supplier list, and the decision, the evidence and the policy
> sections used are all on record.

## 5. User stories

### Supplier contact
- **US-1** As a supplier, I want to send my onboarding documents by email in whatever format I
  have (PDF, Excel, CSV, scan, photo), so that I don't need a special portal.

### Procurement officer
- **US-2** As a procurement officer, I want every onboarding email to become a case
  automatically, so that nothing gets lost in a shared inbox.
- **US-3** As a procurement officer, I want to see the processing happen step by step, so that I
  trust what the system did and can see where something went wrong.
- **US-4** As a procurement officer, I want the data from every document extracted for me, with
  the source text next to each value, so that I can verify it in seconds instead of retyping.
- **US-5** As a procurement officer, I want missing or unreadable information marked as missing,
  never guessed, so that I can rely on what is shown.
- **US-6** As a procurement officer, I want each case checked against the onboarding policy, with
  the policy section quoted, so that I know exactly which rule a problem comes from.
- **US-7** As a procurement officer, I want to be warned when a "new" supplier already exists
  under another name, or when bank details differ from what we hold, so that I don't create
  duplicates or fall for bank-detail fraud.
- **US-8** As a procurement officer, I want clean cases and problem cases in separate queues, so
  that I can approve clean ones quickly and spend my time on the hard ones.
- **US-8a** As a procurement officer, I want every problem labelled with its kind of risk
  (compliance, financial & fraud, duplicate supplier, data quality), so that I can
  see at a glance what I am dealing with.
- **US-9** As a procurement officer, I want to approve, correct or reject a case, so that the final
  decision is always mine.
- **US-10** As a procurement officer, I want to ask questions about a case in a chat, so that I can
  check the policy or the supplier list without leaving the case.
- **US-11** As a procurement officer, I want broken emails (no attachment, corrupt or unsupported
  file) shown as cases with a clear reason, so that I can follow up with the supplier.

### Procurement manager
- **US-12** As a procurement manager, I want the final approval of every supplier to come from a
  person, so that accountability stays with my team.
- **US-12a** As a procurement manager, I want every compliance decision to carry a confidence
  level, and low-confidence decisions flagged for my team's feedback, so that people spend their
  time where the system is unsure.
- **US-13** As a procurement manager, I want high-risk cases (changed bank details, possible
  duplicate suppliers) marked clearly and never fast-tracked, so that the riskiest cases always get a careful
  look.
- **US-14** As a procurement manager, I want a record of every case — what arrived, what was
  extracted, which rules and policy sections were used, and who decided what — so that I can
  answer an auditor.
- **US-15** As a procurement manager, I want to know how accurate the extraction is, measured,
  so that I can trust the system with my team's time.

### Finance
- **US-16** As finance, I want bank details verified across documents and any change to an
  existing supplier's bank details flagged as high risk, so that we never pay a fraudster.

## 6. Demo scenarios (for the recording)

| # | Email | Attachments | Expected outcome |
|---|---|---|---|
| 1 | **New supplier, clean pack** (IT services) | Registration form (XLSX), insurance certificate (text PDF), bank letter (text PDF) | **Fast-track** — "Verified – awaiting sign-off"; officer approves |
| 2 | **New supplier, messy pack** (on-site cleaning contractor) | Registration form (scanned PDF), insurance certificate (phone-photo PNG) with cover below the policy minimum, bank letter missing | **Needs attention** — cover below Policy §4.2, bank letter missing; officer uses the chat |
| 3 | **"New" supplier that already exists, with new bank details** | Registration form (text PDF) under a slightly different company name, bank letter with a different IBAN | **High risk** — possible duplicate of an existing supplier + bank-detail change; never fast-tracked |

Edge cases to show if time allows (sample cases 4–6, B38): an email that is not an onboarding
request (no attachment), a pack with a corrupt PDF and an unsupported .docx, and a merged PDF
holding two documents.

## 7. Out of scope (for this story)

Supplier self-service portal, contract negotiation, payments and ERP integration, supplier
performance tracking.
