# M1 · Phase 8 — UI and usability

**Status:** ✅ Complete — signed off Sat 28 Nov 2026. Plan approved Sat 28 Nov 2026 —
decisions D-P8a–j and proposals P1–P5. Tasks done; exit test passes (279 unit, 71 integration).
Part of [m1-plan.md](../m1-plan.md). Decisions: [technical-decisions.md](../technical-decisions.md) ·
[business-assumptions.md](../business-assumptions.md).

## Goal

The officer can walk through the three demo scenarios without explanation: a shared app shell and
one hand-written stylesheet (design tokens, no build step, still Jinja + HTMX), a queues dashboard,
a clearer inbox with filters, the live pipeline as a readable timeline, and a case page laid out
for review (evidence, findings by risk, confidence, actions, chat).

**Starting point (Phase 3):** 8 Jinja templates; all CSS inline in `base.html` (~35 rules); HTMX
loaded from unpkg; one inline `style=` in `email.html`; nav = Inbox · System status.

Settled in m1-plan (28 Nov): separate phase · after Phase 7 · scope = layout + design system,
inbox + live view, queues dashboard, case page + review UX · own CSS, no build step.

**Task-file check (28 Nov):** the reviewers grade a screen recording of 3 attachments processed end to
end, on: works end to end · extraction quality · RAG adds value · handling things going wrong ·
architecture · scalability · extensibility. Phase 8 therefore also makes RAG, the agent harness and
scaling **visible** (D-P8j), and cuts phone width, which is not graded.

Out of scope: phone width (D-P8j), login, user settings, i18n, pages that Phases 3–7 don't already have (except the
queues dashboard).

## Acceptance criteria

Phase 8 is complete when every box is ticked.

**Exit test**
- [x] Every page uses the shared layout and stylesheet; no inline styles left in templates (test)
- [x] Queues dashboard shows the three queues with counts; the inbox filters by status / queue
- [x] The live view shows the pipeline as a timeline with step status and timing, updating without refresh
- [x] The case page shows each field with its source quote and page, findings by risk, and the review actions
- [x] The case page shows the agent's tool calls (query, retrieved policy sections / supplier records, scores) linked to the findings they produced (D-P8j)
- [x] The system page shows RabbitMQ queue depth and active Celery workers (D-P8j)
- [x] Pages work on a laptop screen in light and dark mode (phone width cut, D-P8j)
- [x] Text and badges meet WCAG AA contrast in both modes; every action is reachable by keyboard
- [x] The 3 demo scenarios can be walked through in the UI without explanation (shown at the demo)
- [x] `uv run pytest` and `uv run pytest -m integration` are green

**Sign-off**
- [x] Decisions made in this phase logged (T97–T102)
- [x] Demo shown and approved (Sat 28 Nov, in Chrome; plus a brand-new supplier email)
- [x] Committed and pushed; phase marked ✅ in [m1-plan.md](../m1-plan.md)

## Decisions settled for this phase (Sat 28 Nov)

Each row's last column records the user's choice. Logged as decision-log rows in task 9.

| ID | Question | Options | Decision |
|---|---|---|---|
| D-P8a | Visual direction (from m1-plan) | Shown as mock-ups in chat (28 Nov): **A** "Ledger" — calm, dense, neutral greys, one accent, table-first, for long review sessions · **B** "Signal" — queue colour carries the page (coloured header band per queue), larger type, card-based · **C** "Dossier" — document-like case page, evidence side-by-side with findings, serif headings | **Decided 28 Nov: A (Ledger)** — neutral greys, one accent, colour only in small badges, table-first |
| D-P8b | Officer's home page (from m1-plan) | **A** queues dashboard (three queue columns with counts + the newest cases; inbox one click away) · **B** inbox stays home; dashboard is a separate page | **Decided 28 Nov: A (queues dashboard)** |
| D-P8c | Case page layout | **A** two columns on wide screens: evidence (documents + fields + quotes) left; summary (queue, confidence + reasons, findings by risk, actions) right and sticky; chat as a drawer · **B** single column with tabs (Evidence · Findings · Decision · Chat) · **C** single long column | **Decided 28 Nov: A (two columns)** — the agent + RAG panel (D-P8j) sits in the right column |
| D-P8d | HTMX source | **A** vendored into `static/` (exact version) · **B** keep unpkg CDN | **Decided 28 Nov: A (vendored)** |
| D-P8e | Fonts | **A** system font stack · **B** a self-hosted web font (e.g. Inter, files in `static/`) · **C** Google Fonts | **Decided 28 Nov: A (system font stack)** |
| D-P8f | Dark mode | **A** follows the system setting (`prefers-color-scheme`) only · **B** system + a toggle remembered in `localStorage` | **Decided 28 Nov: A (follow system)** |
| D-P8g | Icons | **A** a small inline SVG sprite (≈12 icons copied from Lucide, ISC licence, attribution in README) · **B** no icons, text + colour only · **C** emoji | **Decided 28 Nov: A (SVG sprite, Lucide, ISC)** |
| D-P8h | Live timeline grouping | **A** steps grouped into stages — Intake · Reading · Verification · Decision — each with its own status and duration · **B** flat list of steps with icons and timings | **Decided 28 Nov: A (four stages)** |
| D-P8j | Scope vs the task file (what the reviewers need to see) | Reviewer-focused views: agent + RAG panel · JSON view per document · tools page · system page (queues / workers). Cuts: phone width · dark mode · WCAG contrast test · nav counts | **Decided 28 Nov:** add the **agent + RAG panel** and the **system page (queues / workers)**; cut **phone width** only (dark mode, contrast test, nav counts stay) |
| D-P8i | Inbox filters | **A** query parameters (`?status=…&queue=…`) applied server-side; HTMX polling keeps the filter; links are shareable · **B** client-side JS filtering | **Decided 28 Nov: A (server query params)** |

## Proposals in this plan — approved 28 Nov (✅)

| # | Proposal | Alternative |
|---|---|---|
| P1 ✅ | One stylesheet `web/static/app.css` with tokens on `:root` (colours, spacing, radius, type scale), dark values under `prefers-color-scheme`; served by FastAPI `StaticFiles`; components: shell, badge, card, table, timeline, button, form, drawer | Several CSS files |
| P2 ✅ | Queue / status colours defined once as tokens and reused by every badge, dashboard column and case header (Fast-track green, Needs attention amber, High risk red, processing blue, neutral grey) | Colours per page |
| P3 ✅ | Template structure: `base.html` (shell) + partials per component (`_badge.html`, `_finding.html`, `_field_row.html`, `_timeline_stage.html`); pages only compose partials | Keep page templates as they are |
| P4 ✅ | Tests: a template lint test (no `style=` attributes, no `<style>` blocks outside `base.html`'s link, every page extends `base.html`); page render tests for each queue state; contrast of each token pair checked by a small script in the test suite | Manual review only |
| P5 ✅ | Flagged emails and High risk cases get a visible banner with the action; the nav shows live counts (Needs attention, High risk, Flagged) refreshed with the inbox polling | No counts in the nav |

## Layout

```
src/onboarding/web/
  static/
    app.css                  # P1 tokens + components
    htmx.min.js              # D-P8d
    icons.svg                # D-P8g
  templates/
    base.html                # shell, nav with counts (P5)
    dashboard.html           # queues (D-P8b)
    inbox.html · _rows.html  # filters (D-P8i)
    email.html · _timeline_stage.html · _step.html   # timeline (D-P8h)
    request.html · _field_row.html · _finding.html · _badge.html   # case page (D-P8c)
```

## Tasks

| # | Task | Files | Tests | Status |
|---|---|---|---|---|
| 1 | Tokens, components, static serving, vendored HTMX, icon sprite (P1, P2, D-P8d/e/f/g) | `static/*`, `app.py` | unit: static files served; template lint (P4) | ✅ |
| 2 | Shell + nav counts (P5) | `base.html`, `views.py` | unit: counts per state | ✅ |
| 3 | Queues dashboard (D-P8b) | `dashboard.html`, `views.py`, `app.py` | unit: three queues, counts, newest cases | ✅ |
| 4 | Inbox filters (D-P8i) | `inbox.html`, `_rows.html`, `views.py` | unit: each filter; polling keeps it | ✅ |
| 5 | Live view timeline (D-P8h) | `email.html`, `_timeline_stage.html`, `_step.html` | unit: steps → stages, durations | ✅ |
| 6 | Case page layout + review UX (D-P8c, P3) | `request.html`, partials | unit: renders each queue state; actions present / disabled | ✅ |
| 7 | Dark mode + contrast + keyboard pass (P4) | `app.css` | unit: contrast check; manual: dark mode | ✅ |
| 7a | Agent + RAG panel on the case page (D-P8j): tool calls from the `agent` step detail — tool, query, retrieved items with scores — each linked to the findings that cite them | `request.html`, `_tool_call.html`, `views.py` | unit: case with tool calls renders query, results, links to findings; no IBAN shown in queries (T72) | ✅ |
| 7b | System page: RabbitMQ queue depth (management API) + active Celery workers (`inspect`) (D-P8j) | `health.py` / `views.py`, `status.html` | unit: fake broker / inspect responses render; broker down → shown, page still loads | ✅ |
| 8 | Walkthrough of the 3 demo scenarios (screenshots in the browser pane) | — | manual | ✅ |
| 9 | Decision-log rows; m1-plan D-P8a/b resolved, Phase 8 links here | `docs/*.md` | — | ✅ |

## Estimate

No estimate in the M1 plan yet; **~3.75–4.25 h** for the scope above (+45 min agent + RAG panel, +30 min system page, −20 min phone width).

## Build notes (Sat 28 Nov)

- **Design plan (Ledger):** paper `#f6f7f9`, surface `#ffffff`, ink `#1d232b`, muted `#5c6672`,
  rule `#dde1e6`, one accent (deep teal `#0f6b75`); queue colours only in badges and markers; system
  font stack with tabular figures; the one bold element is the case page's **confidence ledger**
  (100, each penalty, ruled total). Avoided: uppercase eyebrows, mono labels, identical card grids.
- **Pages:** `/` queues dashboard · `/inbox` with status / queue filters · `/emails/{id}` four-stage
  timeline (SSE sends the whole timeline) · `/requests/{id}` two columns with sticky verdict rail,
  findings by risk, decision panel, agent + RAG panel (tool calls, retrieved items, scores, links to
  citing findings) and chat · `/status` health, RabbitMQ queue depth (management API), workers.
- **Chat:** Markdown bold now renders (was raw `**` in Phase 7).
- **B43 moved into code:** the live agent did not flag case 6's CSV bank export in every run, so
  `bank_letter_format` (§3, T97) now fails it deterministically; case 6 → Needs attention always.
- **Test data hygiene:** live tests that approve a case now delete the supplier rows they create
  (otherwise the next run sees case 1 as a duplicate). Two leftover test-created Lumen rows were
  removed from the dev database with the user's OK.
- **Leftover dev data:** ~65 requests from earlier phases still sit in *processing* (created before
  routing existed); they show in the dashboard's "being processed" count.
- **Tests:** `tests/test_ui.py` (template lint, WCAG AA contrast of every token pair in light and
  dark mode, tones, timeline, page renders incl. broker-down system page, agent panel links), web
  integration tests for dashboard / filters / nav counts; older tests updated for the new pages.
- **Demo with an unseen supplier:** a new fictional email (Kanaal Freight Services B.V., not in the
  sample set) went through end to end and was routed to Needs attention for insurance expiring within
  30 days (§4.1), every field read correctly incl. from the insurance photo. Still open (seen again):
  quotes containing a `<br>` from the PDF reader fail the quote check, capping a correct field at 0.50.
