"""Placeholder-safe streaming: placeholders split over chunks are restored (D-P7h)."""

from onboarding.domain.rules.review.stream_restore import MAX_HOLD, StreamRestorer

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
