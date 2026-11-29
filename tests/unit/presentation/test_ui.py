"""Phase 8 UI: template lint (P4), WCAG AA contrast of every token pair in light and dark mode,
badge tones, timeline stages, and rendering of the new pages from plain data."""

import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from onboarding.presentation.web import view_helpers
from onboarding.presentation.web.dependencies import templates

WEB = Path(__file__).resolve().parents[3] / "src/onboarding/presentation/web"
TEMPLATES = WEB / "templates"
CSS = (WEB / "static" / "app.css").read_text()

# ── template lint (P4) ──────────────────────────────────────────────────────────


def test_no_inline_styles_and_every_page_uses_the_shell():
    for path in TEMPLATES.glob("*.html"):
        text = path.read_text()
        assert "style=" not in text, f"{path.name} has an inline style"
        assert "<style" not in text, f"{path.name} has a <style> block"
        if not path.name.startswith("_") and path.name != "base.html":
            assert text.lstrip().startswith('{% extends "base.html" %}'), (
                f"{path.name} doesn't extend base.html"
            )


def test_base_links_the_stylesheet_and_vendored_htmx():
    base = (TEMPLATES / "base.html").read_text()
    assert "asset_url('app.css')" in base and "asset_url('htmx.min.js')" in base and "unpkg" not in base
    assert (WEB / "static" / "htmx.min.js").stat().st_size > 40_000
    sprite = (WEB / "static" / "icons.svg").read_text()
    assert "Lucide" in sprite and 'id="i-search"' in sprite


def test_static_urls_carry_a_content_version(tmp_path, monkeypatch):
    from onboarding.presentation.web import dependencies

    monkeypatch.setattr(dependencies, "STATIC_DIR", tmp_path)
    (tmp_path / "app.css").write_text("body { color: red; }")
    first = dependencies.asset_url("app.css")
    assert re.fullmatch(r"/static/app\.css\?v=[0-9a-f]{10}", first)
    assert dependencies.asset_url("app.css") == first  # same file, same URL
    (tmp_path / "app.css").write_text("body { color: blue; }")
    assert dependencies.asset_url("app.css") != first  # changed file, new URL


def test_pages_link_versioned_css_scripts_and_icons():
    html = templates.get_template("base.html").render(nav="inbox")
    assert re.search(r'href="/static/app\.css\?v=[0-9a-f]{10}"', html)
    assert re.search(r'src="/static/htmx\.min\.js\?v=[0-9a-f]{10}"', html)
    assert re.search(r'href="/static/icons\.svg\?v=[0-9a-f]{10}#i-inbox"', html)


def test_pipeline_stays_horizontal_and_scrolls_sideways_when_narrow():
    stepper = re.search(r"\.stepper \{[^}]*\}", CSS).group(0)
    assert "repeat(4, minmax(220px, 1fr))" in stepper and "overflow-x: auto" in stepper
    assert CSS.count(".stepper {") == 1  # no narrow-screen rule stacks the stages


# ── contrast (WCAG AA, P4) ──────────────────────────────────────────────────────


def _tokens(block: str) -> dict[str, str]:
    return dict(re.findall(r"--([a-z-]+):\s*(#[0-9a-fA-F]{6})", block))


LIGHT = _tokens(CSS.split("@media (prefers-color-scheme: dark)")[0])
DARK = {
    **LIGHT,
    **_tokens(CSS.split("@media (prefers-color-scheme: dark)")[1].split("/* ── base")[0]),
}


def _luminance(hex_colour: str) -> float:
    channels = [int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float:
    la, lb = sorted([_luminance(a), _luminance(b)], reverse=True)
    return (la + 0.05) / (lb + 0.05)


PAIRS = [
    ("ink", "paper"), ("ink", "surface"), ("muted", "surface"), ("muted", "paper"),
    ("accent", "surface"), ("accent-ink", "accent"), ("accent", "accent-soft"),
    ("ok-ink", "ok-bg"), ("warn-ink", "warn-bg"), ("risk-ink", "risk-bg"),
    ("info-ink", "info-bg"), ("neutral-ink", "neutral-bg"), ("risk-ink", "surface"),
]  # fmt: skip


@pytest.mark.parametrize("mode", ["light", "dark"])
@pytest.mark.parametrize(("fg", "bg"), PAIRS)
def test_text_and_badges_meet_wcag_aa(mode, fg, bg):
    t = LIGHT if mode == "light" else DARK
    ratio = contrast(t[fg], t[bg])
    assert ratio >= 4.5, f"{mode}: {fg} on {bg} is {ratio:.2f}:1"


# ── helpers ─────────────────────────────────────────────────────────────────────


def test_tones_and_labels():
    assert (
        view_helpers.tone("fast_track") == "ok" and view_helpers.tone("needs_attention") == "warn"
    )
    assert view_helpers.tone("high_risk") == "risk" and view_helpers.tone("processing") == "info"
    assert view_helpers.tone("whatever") == "neutral"
    assert (
        view_helpers.label("high_risk") == "High risk"
        and view_helpers.label("mandatory_documents") == "Mandatory documents"
    )


def _step(name, status="done", duration=1.0):
    return {
        "id": name,
        "step": name,
        "label": name,
        "status": status,
        "detail": {},
        "duration": duration,
    }


def test_timeline_groups_steps_into_four_stages():
    stages = view_helpers.timeline([_step("received"), _step("gate"), _step("read_file", "started", None),
                             _step("extract", duration=2.5)])  # fmt: skip
    by = {s["key"]: s for s in stages}
    assert [s["key"] for s in stages] == ["intake", "reading", "verification", "decision"]
    assert by["intake"]["status"] == "done" and by["intake"]["duration"] == 2.0
    assert by["reading"]["status"] == "running" and by["reading"]["duration"] == 2.5
    assert by["verification"]["status"] == "pending" and by["decision"]["steps"] == []
    assert view_helpers.timeline([_step("routing", "failed")])[3]["status"] == "failed"


def test_timeline_renders_stages_across_with_their_events_under_each():
    stages = view_helpers.timeline(
        [_step("received"), _step("gate"), _step("read_file", "started", None)]
    )
    html = templates.get_template("_timeline.html").render(stages=stages)
    order = [html.index(f"<h3>{t}</h3>") for t in ("Intake", "Reading", "Verification", "Decision")]
    assert order == sorted(order) and html.count('class="stage is-') == 4
    assert 'class="stage is-done"' in html and 'class="stage is-running"' in html
    # events sit inside their own stage, before the next stage starts
    assert html.index("received") < html.index("<h3>Reading</h3>") < html.index("read_file")
    assert 'class="step is-started"' in html and html.count("Not started.") == 2
    assert "Running · 1 of 4 stages done · 2.0 s" in " ".join(html.split())


def test_timeline_shows_the_file_name_under_per_file_events():
    read = {**_step("read_file"), "detail": {"file": "bank_letter.pdf", "type": "pdf"}}
    html = templates.get_template("_timeline.html").render(stages=view_helpers.timeline([read]))
    assert '<div class="step-file muted small">bank_letter.pdf</div>' in html
    plain = templates.get_template("_timeline.html").render(
        stages=view_helpers.timeline([_step("received")])
    )
    assert "step-file" not in plain


# ── rendering from plain data ───────────────────────────────────────────────────

NOW = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)


def _render(name, **context):
    return templates.get_template(name).render(request=None, **context)


def test_dashboard_renders_three_queues_with_counts():
    d = {"queues": [
        {"value": "fast_track", "title": "Fast-track", "tone": "ok", "count": 2,
         "cases": [{"id": "r1", "subject": "Lumen", "sender": "a@b", "confidence": 100, "at": NOW}]},
        {"value": "needs_attention", "title": "Needs attention", "tone": "warn", "count": 0, "cases": []},
        {"value": "high_risk", "title": "High risk", "tone": "risk", "count": 1, "cases": []},
    ], "in_progress": 3, "approved": 1, "rejected": 0, "flagged": 2}  # fmt: skip
    html = _render("dashboard.html", d=d, nav="queues")
    assert "Fast-track" in html and "Needs attention" in html and "High risk" in html
    assert (
        'href="/requests/r1"' in html and "No cases here." in html and 'aria-current="page"' in html
    )


def test_inbox_keeps_the_filter_in_its_polling_url():
    html = _render("inbox.html", rows=[], status="flagged", queue=None, nav="inbox",
                   email_filters=view_helpers.EMAIL_FILTERS, queue_filters=view_helpers.QUEUE_FILTERS)  # fmt: skip
    assert 'hx-get="/inbox/rows?status=flagged"' in html and "No emails match" in html


def test_system_page_handles_broker_down_and_shows_queues():
    from onboarding.infrastructure.health import Health

    down = _render(
        "status.html", health=Health(True, False, 0), queues=None, workers=None, nav="status"
    )
    assert "not reachable" in down and "could not be inspected" in down
    up = _render("status.html", health=Health(True, True, 1), nav="status",
                 queues=[{"name": "onboarding", "messages": 3, "ready": 2, "unacked": 1, "consumers": 1}],
                 workers=[{"name": "celery@w1", "concurrency": 4, "active": 1, "processed": 9}])  # fmt: skip
    assert "onboarding" in up and "celery@w1" in up


def test_agent_panel_links_retrieved_items_to_findings():
    call = {"tool": "lookup_supplier", "query": "Van der Molen", "error": None, "hits": [
        {"ref": None, "title": "Vandermolen Logistics B.V.", "kind": "supplier", "score": 0.031, "findings": ["f1", "f2"]},
        {"ref": None, "title": "Gelder Warehousing B.V.", "kind": "supplier", "score": 0.016, "findings": []},
    ]}  # fmt: skip
    html = _render("_tool_call.html", call=call)
    assert "Supplier search" in html and "Van der Molen" in html
    assert 'href="#finding-f1"' in html and "cited by 2 findings" in html and "0.031" in html
    assert html.count('class="cited"') == 1
