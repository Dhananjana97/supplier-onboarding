"""IBAN redaction and restore (T71, T72)."""

import pytest

from onboarding.domain.redaction import contains_iban, redact, restore


@pytest.mark.parametrize(
    "iban",
    [
        "NL61 NHVB 0417 2905 31",  # spaced
        "NL61NHVB0417290531",  # unspaced
        "nl61nhvb0417290531",  # lower case
        "NL61 NHVB 0417\n2905 31",  # wrapped over a line
        "NL61 NHVB | 0417 2905 31",  # broken by a table separator
        "NL00NHVB0417290531",  # invalid checksum — still redacted
        "BE42 7310 0452 8154",
    ],
)
def test_iban_shapes_are_redacted(iban):
    mapping: dict[str, str] = {}
    out = redact(f"Account: {iban} (main)", mapping)
    assert out == "Account: [IBAN_1] (main)" and mapping == {"[IBAN_1]": iban}


def test_other_numbers_are_left_alone():
    text = (
        "VAT NL859201734B01 · BE0712458903 · policy HL-GL-2026-118734 · KvK 74120385 · BIC NHVBNL2A"
    )
    assert redact(text, {}) == text


def test_two_ibans_get_two_placeholders_and_repeats_reuse_one():
    mapping: dict[str, str] = {}
    out = redact("A NL61NHVB0417290531 B NL52GRBK0551027384 again NL61 NHVB 0417 2905 31", mapping)
    assert out == "A [IBAN_1] B [IBAN_2] again [IBAN_1]"


def test_restore_reaches_nested_values():
    mapping = {"[IBAN_1]": "NL61 NHVB 0417 2905 31"}
    data = {"iban": {"value": "[IBAN_1]", "quote": "IBAN: [IBAN_1]"}, "list": ["x [IBAN_1]"]}
    assert restore(data, mapping) == {
        "iban": {"value": "NL61 NHVB 0417 2905 31", "quote": "IBAN: NL61 NHVB 0417 2905 31"},
        "list": ["x NL61 NHVB 0417 2905 31"],
    }


def test_fail_closed_check_finds_odd_formatting():
    assert contains_iban("NL61-NHVB-0417-2905-31")  # dashes are not redacted, but are caught
    assert not contains_iban("Thanks, see you on 2026-11-20 at 10:00")
