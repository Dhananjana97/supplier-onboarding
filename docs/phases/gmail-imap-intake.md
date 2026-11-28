# Gmail intake over IMAP

**Status:** APPROVED Sat 28 Nov 2026 — decisions D-G1–D-G8 settled and proposals P1–P5 approved
by the user (below). **Built Sat 28 Nov on `main`; committed and pushed (18700aa).** Live check passed; waiting on the demo
sign-off.
Requested by the user on 28 Nov: connect the app to a real Gmail inbox **without deploying it**.
Options compared in chat (IMAP + App Password · Gmail API with OAuth · Gmail `watch` + Pub/Sub ·
manual download); the user chose **IMAP with an App Password**.
Related: [requirements.md](../requirements.md) R6 · [technical-decisions.md](../technical-decisions.md)
T27, T28 · [architecture.md](../architecture.md).

## Goal

A real email sent to a Gmail address shows up in the app's inbox page and runs through the same
pipeline as a dropped `.eml` file, with no public URL. The app **pulls** mail from Gmail
(`imap.gmail.com:993`, TLS), so it runs from a laptop or Docker as is.

Nothing after intake changes: Gmail returns each message as raw RFC 822 bytes, the same format as
an `.eml` file, so the gate, extraction, RAG, checks, routing and UI are untouched. The drop
folder stays, and stays the default, so reviewers can run the repo without a Gmail account.

**Task-file link:** "Email intake — set up a webhook or trigger that receives an email with a file
attachment." A poller on a real mailbox is a trigger; in the recording, an email sent from a phone
appears in the inbox page. It also gives a concrete answer to "extensibility": a second mail
source behind the same intake, and the README names Gmail API / `watch` + Pub/Sub as the
production path.

## Acceptance criteria

**Exit test**
- [x] With `IMAP_USER` / `IMAP_PASSWORD` set, an email with an attachment sent to the demo Gmail
      account appears in the inbox page within one poll interval and runs end to end
- [x] That email is marked read in Gmail after the app has it, and is not taken in twice
- **Live check, Sat 28 Nov 14:10 (UTC):** the case 1 email (Lumen, 3 attachments) sent by the user
  was picked up ~2 s after arrival as `gmail-1-667.eml`, taken in by the watcher, and ran all 23
  pipeline steps in ~22 s → **Fast-track, confidence 100 (high)**; Gmail shows it read (0 unread),
  one file in `processed/`. `uv run pytest -m gmail` passed
- [x] Without IMAP settings, the stack runs exactly as before (drop folder only); the `gmail` service, if
      started, stops with a clear message
- [x] A wrong password or no network is logged clearly and the poller keeps retrying; it never
      crashes the stack and never marks an email read that the app did not save
- [x] The App Password is only in `.env` (git-ignored), never in logs, code or committed files
- [x] Unit tests (fake IMAP client) and an integration test (poller → intake → database) green;
      full suite run at the end: unit 324 passed; integration 80 passed, 1 failed — the known open
      `test_review_chat_e2e` (live chat, Phase 9), unrelated to this change; `-m gmail` skipped (no account yet)

**Sign-off**
- [x] Decisions logged (T110, T111; T27 amended; R6 status updated)
- [x] README section: how to create the Gmail account, App Password and `.env` values
- [ ] Demo shown and approved
- [x] Committed and pushed to `main` (18700aa, Sat 28 Nov)

## Decisions settled (Sat 28 Nov)

| ID | Question | Decision |
|---|---|---|
| D-G1 | Which mail source | **IMAP with a Gmail App Password** (needs 2-step verification on the account). Not Gmail API / OAuth, not a push webhook |
| D-G2 | Which account | **A new Gmail account made for the demo** — the user's own mail never reaches the LLM (only IBANs are redacted today, T72) |
| D-G3 | Which mail | **All unread mail in `INBOX`** — the gate decides what is onboarding |
| D-G4 | After intake | **Mark as read** (`\Seen`); the Message-ID check (R5) still guards against repeats. Poll interval **configurable, default 15 s** (`IMAP_POLL_SECONDS`) |
| D-G6 | How it runs in Docker Compose | **Its own service `gmail`** under a Compose profile (`docker compose --profile gmail up`). Each process does one job: a slow or failing Gmail connection (timeouts, login back-off) can't hold up the folder watcher, the poller stays a plain loop with no threads, logs are separate (`docker compose logs gmail`), and reviewers without Gmail see no change. Rejected: run inside the existing `intake` service when `IMAP_USER` is set (fewer services, but needs a thread to keep the watcher responsive, and one crash takes both down) |
| D-G5 | How a fetched email reaches intake | **The poller writes each message to `data/inbox/` as an `.eml` file** (written under a temporary name, then renamed, so the watcher never sees half a file); the existing watcher takes it from there. Intake code unchanged; the email is marked read once the file is on disk. A crash between write and mark-read only causes a repeat, which the Message-ID check skips. Rejected: split `intake_file(path)` into `intake_raw(bytes, source)` and call it from the poller (touches tested intake code) |
| D-G7 | Where it is built | **On `main`, now.** Small and self-contained; the clean-architecture refactor (draft, not started) later moves `worker/gmail_poller.py` into `presentation/intake/` with the watcher. Rejected: after the refactor; on `refactor/clean-architecture` |
| D-G8 | Keep our own copy of each Gmail email, or fetch it from Gmail when needed | **Keep our own copy** — the raw email is saved in storage (`data/storage/emails/<id>.eml`) on receipt, as for dropped files (T28, T29). Reasons: (1) the pipeline re-reads the raw email many times (gate, request creation, flagged emails, re-runs) across several workers, so fetching from Gmail would put the password in every worker and add network calls and rate limits; (2) an email can be deleted, moved or archived in Gmail, and the case would lose the evidence its approve / reject decision was based on — onboarding with bank details needs a record of exactly what was received; (3) Gmail can be down or the App Password revoked (the README says to revoke it after the demo), and old cases must still open; (4) IMAP UIDs are not stable (`UIDVALIDITY` can reset), so finding the email again means a slower search by Message-ID; (5) one code path for every source: the pipeline only knows "the raw email is in storage". Rejected: store only a Gmail reference (Message-ID) and fetch on demand. Not changed here: the duplicate file in `data/processed/` (existing T28 behaviour) |


## Proposals in this plan — approved 28 Nov (✅)

| # | Proposal | Alternative |
|---|---|---|
| P1 ✅ | A small `MailboxClient` interface (`unseen_uids()`, `fetch_raw(uid)`, `mark_seen(uid)`); `ImapMailbox` implements it with stdlib `imaplib`, tests use a fake. No new dependency | Call `imaplib` directly in the loop (hard to test) |
| P2 ✅ | Fetch with `BODY.PEEK[]` (does not mark read), so an email is marked read **only after** it is handed off | Plain `RFC822` fetch (marks read on fetch; a crash would lose it) |
| P3 ✅ | Failure handling: login or network error → log one line (no password), wait, reconnect with back-off up to 5 min; one bad message → log and leave it unread, carry on with the rest | Exit on error and rely on Compose restart |
| P4 ✅ | File name `gmail-<uidvalidity>-<uid>.eml`, so the step detail and logs show which Gmail message it was | Random name |
| P5 ✅ | An optional live test (`-m gmail`) against the real account, skipped when no IMAP settings are present; not run in CI | No live test |

## Layout

```
src/onboarding/
├── application/ports.py              # + MailboxClient interface (P1)
├── infrastructure/
│   ├── config.py                     # + imap_host, imap_port, imap_user, imap_password,
│   │                                 #   imap_folder ("INBOX"), imap_poll_seconds (15)
│   └── imap_mailbox.py               # ImapMailbox (imaplib, TLS, BODY.PEEK[], \Seen)
└── worker/
    └── gmail_poller.py               # loop: unseen → fetch → write .eml → mark seen (D-G5)
                                      # run: python -m onboarding.worker.gmail_poller
tests/
├── test_gmail_poller_units.py        # fake mailbox: hand-off, mark-after-write, errors, names
└── integration/test_gmail_intake.py  # fake mailbox → poller → watcher → email row saved
docker-compose.yml                    # + `gmail` service, profile "gmail" (D-G6)
.env.example                          # + IMAP_* settings (empty)
```

## Tasks

| # | Task | Status |
|---|---|---|
| 1 | Settings + `.env.example` (`IMAP_HOST=imap.gmail.com`, `IMAP_PORT=993`, `IMAP_USER`, `IMAP_PASSWORD`, `IMAP_FOLDER=INBOX`, `IMAP_POLL_SECONDS=15`) | ✅ |
| 2 | `MailboxClient` interface + `ImapMailbox` (P1, P2) | ✅ |
| 3 | `gmail_poller.py`: hand-off per D-G5, atomic write, mark read after hand-off, back-off (P3), names (P4) | ✅ |
| 4 | Unit tests with a fake mailbox; integration test through the watcher into the database | ✅ |
| 5 | Compose service per D-G6; README section (account, 2-step verification, App Password, `.env`, `--profile gmail`) | ✅ |
| 6 | Decision row (amends T27 "`.eml` files only"; T28 already left room for IMAP); R6 status → built | ✅ |
| 7 | Full test suite; live check: send an email with an attachment, watch it run end to end | ✅ |

## Estimate

About 1.5–2 hours including tests and docs, plus ~10 minutes for the user to create the Gmail
account, turn on 2-step verification and create the App Password.

## What the user does (cannot be done by Claude)

1. Create the new Gmail account.
2. Turn on 2-step verification, then create an App Password (Google Account → Security → App
   passwords).
3. Put `IMAP_USER` and `IMAP_PASSWORD` in `.env`.

## Privacy impact (T71, T72)

- Every unread email in the demo inbox reaches the gate; one that fails the keyword rule goes to
  the LLM gate (T66). Email bodies are redacted for IBANs only; names, addresses and phone numbers
  are not (R49c gap), and images are not redacted (R49b). D-G2 (a demo-only account) keeps real
  personal mail out.
- The App Password gives full mailbox access, so it is treated as a secret: `.env` only, never
  logged, and the README says to revoke it after the demo.

## Risks

- Google may disable App Passwords for some account types (Workspace admin policy, Advanced
  Protection). A personal `@gmail.com` account with 2-step verification supports them.
- Spam: a first email from an unknown sender may land in Spam, not `INBOX`. The README says to
  check Spam and mark "Not spam" before the recording.
- Network during the recording: the drop folder stays as the fallback.
