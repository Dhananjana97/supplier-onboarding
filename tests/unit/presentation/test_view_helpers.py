"""Chat answers rendered as HTML with citation badges."""

from onboarding.presentation.web.view_helpers import render_answer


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
