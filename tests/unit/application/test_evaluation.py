"""Accuracy evaluation: comparison by field type, summaries, threshold, report (Phase 9)."""

import pytest

from onboarding.application.evaluation.accuracy import (
    CORRECT,
    INVENTED,
    MISSED,
    WRONG,
    CaseResult,
    FieldResult,
    band,
    compare,
    summarise,
    threshold_check,
    to_markdown,
)
from onboarding.domain.rules.extraction.document_schema import FieldType


def a(value):
    return {"shown": str(value), "value": value}


def _f(outcome, conf=0.95, fmt="text_pdf", field="company_name", critical=True, got="x"):
    return FieldResult(
        "c1", "f.pdf", fmt, "registration_form", field, outcome, conf, critical, "x", got
    )


@pytest.mark.parametrize(
    ("ftype", "expected", "got_value", "got_norm", "outcome"),
    [
        (FieldType.TEXT, a("Lumen Data Systems B.V."), "lumen data  systems b.v.", None, CORRECT),
        (FieldType.TEXT, a("Lumen"), "Lumina", None, WRONG),
        (FieldType.DATE, a("2026-11-20"), "20-11-2026", "2026-11-20", CORRECT),
        (FieldType.DATE, a("2026-11-20"), "21-11-2026", "2026-11-21", WRONG),
        (FieldType.MONEY, a({"amount": 1000000, "currency": "EUR"}), "€ 1.000.000", {"amount": 1000000.0, "currency": "EUR"}, CORRECT),
        (FieldType.MONEY, a({"amount": 1000000, "currency": "EUR"}), "x", {"amount": 100000, "currency": "EUR"}, WRONG),
        (FieldType.COUNTRY, a("NL"), "Netherlands", "NL", CORRECT),
        (FieldType.IBAN, a("NL61NHVB0417290531"), "NL61 NHVB 0417 2905 31", "NL61NHVB0417290531", CORRECT),
        (FieldType.CHOICE, a("logistics"), "Logistics", "logistics", CORRECT),
        (FieldType.TEXT, None, None, None, CORRECT),
        (FieldType.TEXT, a("Lumen Data"), None, None, MISSED),
        (FieldType.PHONE, None, "06 1234", "06 1234", INVENTED),
    ],
)  # fmt: skip
def test_compare_by_type(ftype, expected, got_value, got_norm, outcome):
    assert compare(ftype, expected, got_value, got_norm) == outcome


def test_summary_breakdowns_and_bands():
    fields = [
        _f(CORRECT),
        _f(CORRECT, 0.5, "photo"),
        _f(WRONG, 0.8, "photo"),
        _f(INVENTED, 0.6, field="trading_name"),
    ]
    s = summarise(fields, [], 90)
    assert s["overall"]["fields"] == 4 and s["overall"]["accuracy"] == 0.5
    assert s["per_format"]["photo"]["correct"] == 1 and s["per_format"]["photo"]["wrong"] == 1
    assert (
        s["by_confidence"]["≥ 0.90"]["accuracy"] == 1.0
        and s["by_confidence"]["< 0.70"]["fields"] == 2
    )
    assert len(s["invented"]) == 1 and len(s["errors"]) == 2
    assert band(None) == "< 0.70"


def test_threshold_holds_or_proposes_a_new_value():
    ok = CaseResult("c1", "onboarding", "onboarding", "fast_track", "fast_track", 100)
    bad = CaseResult(
        "c2",
        "onboarding",
        "onboarding",
        "fast_track",
        "fast_track",
        94,
        critical_wrong=["bank_letter.iban"],
    )
    low = CaseResult(
        "c3",
        "onboarding",
        "onboarding",
        "needs_attention",
        "needs_attention",
        40,
        critical_wrong=["x"],
    )
    assert threshold_check([ok, low], 90) == {
        "threshold": 90,
        "holds": True,
        "misses": [],
        "proposed_threshold": None,
    }
    t = threshold_check([ok, bad, low], 90)
    assert t["holds"] is False and t["misses"] == ["c2"] and t["proposed_threshold"] == 95


def test_markdown_report_has_every_section():
    case = CaseResult("c1", "onboarding", "onboarding", "fast_track", "fast_track", 100, llm_calls=7,
                      slowest_step="agent", slowest_seconds=12.5)  # fmt: skip
    md = to_markdown(summarise([_f(CORRECT), _f(MISSED, got=None)], [case], 90),
                     {"date": "today", "mode": "replay", "models": {"extract": "m"}, "embedding_model": "e"})  # fmt: skip
    for text in ("# Extraction accuracy report", "By source format", "By confidence", "Every error",
                 "threshold (90)", "agent (12.5 s)", "test set is small"):  # fmt: skip
        assert text in md
