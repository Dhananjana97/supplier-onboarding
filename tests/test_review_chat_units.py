"""Phase 7 pure pieces: approval and note rules, placeholder-safe streaming, chat citation
checks and rendering, and redacted streaming through RedactingLLM."""

import pytest

from onboarding.domain.enums import DecisionAction, RequestStatus
from onboarding.domain.rules.review.chat_citations import check_citations
from onboarding.domain.rules.review.review import can_act, can_approve, note_required
from onboarding.domain.rules.review.stream_restore import MAX_HOLD, StreamRestorer
from onboarding.infrastructure.llm.redacting import RedactingLLM, RedactionBlocked
from onboarding.presentation.web.view_helpers import render_answer

FT, NA, HR = RequestStatus.FAST_TRACK, RequestStatus.NEEDS_ATTENTION, RequestStatus.HIGH_RISK

# ── review rules (D-P7b, D-P7c, P2) ─────────────────────────────────────────────


@pytest.mark.parametrize(
    ("status", "mandatory_failed", "form_missing", "ok", "why"),
    [
        (FT, False, False, True, ""),
        (HR, False, False, True, ""),
        (NA, True, False, False, "mandatory document is missing"),
        (NA, False, True, False, "No registration form"),
        (RequestStatus.APPROVED, False, False, False, "final"),
        (RequestStatus.PROCESSING, False, False, False, "still processing"),
    ],
)
def test_approval_rule(status, mandatory_failed, form_missing, ok, why):
    verdict = can_approve(status, mandatory_failed, form_missing)
    assert verdict.ok is ok and why in verdict.reason


def test_note_rule():
    assert note_required(DecisionAction.REJECT, FT) and note_required(DecisionAction.CORRECT, NA)
    assert note_required(DecisionAction.APPROVE, HR)
    assert not note_required(DecisionAction.APPROVE, FT) and not note_required(
        DecisionAction.APPROVE, NA
    )


def test_final_states_refuse_any_action():
    assert not can_act(RequestStatus.REJECTED).ok and not can_act(RequestStatus.APPROVED).ok


# ── placeholder-safe streaming (D-P7g) ──────────────────────────────────────────

MAPPING = {"[IBAN_1]": "NL61 NHVB 0417 2905 31"}


def _run(chunks):
    r = StreamRestorer(MAPPING)
    out = [r.feed(c) for c in chunks]
    return out, "".join(out) + r.flush()


def test_placeholder_split_over_chunks_is_restored():
    out, text = _run(["Pay to [IB", "AN_", "1] now"])
    assert text == "Pay to NL61 NHVB 0417 2905 31 now"
    assert out[0] == "Pay to "  # text before "[" is not delayed
    assert "[IB" not in "".join(out)


def test_citation_marker_reaches_the_browser_whole():
    out, text = _run(["See [[poli", "cy:§4.3]] ok"])
    assert out == ["See ", "[[policy:§4.3]] ok"] and text == "See [[policy:§4.3]] ok"


def test_unclosed_bracket_is_let_through():
    long_text = "[" + "x" * (MAX_HOLD + 5)
    _, text = _run([long_text, " end"])
    assert text == long_text + " end"


class StreamSpy:
    def __init__(self, chunks):
        self.chunks = chunks
        self.seen = None

    def stream(self, role, messages, *, system="", max_tokens=0, tools=None):
        self.seen = (system, messages, tools)
        yield from self.chunks


def test_redacting_stream_sends_placeholders_and_restores_split_ones():
    spy = StreamSpy(["The IBAN is [IBA", "N_1].", " Done"])
    llm = RedactingLLM(spy)
    out = list(
        llm.stream(
            "chat",
            [{"role": "user", "content": "Is NL61 NHVB 0417 2905 31 ok?"}],
            tools=[{"name": "t"}],
        )
    )
    assert "".join(out) == "The IBAN is NL61 NHVB 0417 2905 31. Done"
    _, messages, tools = spy.seen
    assert messages[0]["content"] == "Is [IBAN_1] ok?" and tools == [{"name": "t"}]


def test_redacting_stream_blocks_a_leftover_iban():
    spy = StreamSpy([])
    with pytest.raises(RedactionBlocked):
        list(
            RedactingLLM(spy).stream(
                "chat", [{"role": "user", "content": "NL61-NHVB-0417-2905-31"}]
            )
        )
    assert spy.seen is None


# ── chat citations (D-P7i) ──────────────────────────────────────────────────────

POLICY = {"§4.3": "Bank details", "§5": "Duplicate suppliers"}
SUPPLIERS = {"s-1": "Vandermolen Logistics B.V."}


def test_valid_citations_are_kept_and_labelled():
    a = check_citations(
        "Dup [[supplier:s-1]] per [[policy:§5]] in [[document:a.pdf]].",
        POLICY,
        SUPPLIERS,
        {"a.pdf"},
    )
    assert a.unverified is False
    assert [c["label"] for c in a.citations] == [
        "Vandermolen Logistics B.V.",
        "§5 Duplicate suppliers",
        "a.pdf",
    ]
    assert "[[supplier:s-1]]" in a.content


def test_invalid_citations_are_removed_and_flagged():
    a = check_citations("Rule [[policy:§12]] and [[supplier:nope]].", POLICY, SUPPLIERS, set())
    assert a.unverified is True and a.citations == [] and a.content == "Rule and."


def test_render_answer_escapes_and_badges():
    html = render_answer(
        "<b>x</b> [[policy:§4.3]]\nline",
        [{"kind": "policy", "ref": "§4.3", "label": "§4.3 Bank details"}],
    )
    assert (
        "&lt;b&gt;" in html
        and '<span class="cite"' in html
        and "§4.3 Bank details" in html
        and "<br>" in html
    )
