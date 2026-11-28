"""Phase 9 pure pieces: field comparison per type (D-P9a), breakdowns and confidence bands
(D-P9b), threshold check (D-P9d), recording keys, replay misses and the no-IBAN rule (D-P9e/g)."""

import json

import pytest
from pydantic import BaseModel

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
from onboarding.domain.interfaces.llm import ToolTurn
from onboarding.domain.rules.extraction.document_schema import FieldType
from onboarding.infrastructure.llm.recording import (
    RecordingEmbedder,
    RecordingLLM,
    ReplayMiss,
    call_key,
    pinned_models,
)


def a(value):
    return {"shown": str(value), "value": value}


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


def _f(outcome, conf=0.95, fmt="text_pdf", field="company_name", critical=True, got="x"):
    return FieldResult(
        "c1", "f.pdf", fmt, "registration_form", field, outcome, conf, critical, "x", got
    )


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


class Answer(BaseModel):
    value: str


class Inner:
    def __init__(self):
        self.calls = 0

    def structured(self, role, messages, schema, *, system="", max_tokens=0):
        self.calls += 1
        return schema(value="ok [IBAN_1]")

    def tools(self, role, messages, tools, *, system="", max_tokens=0):
        return ToolTurn("end_turn", [{"type": "text", "text": "done"}])

    def text(self, role, messages, *, system="", max_tokens=0):
        return "NL61 NHVB 0417 2905 31"


def test_record_then_replay_without_the_provider(tmp_path):
    msgs = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "hi"},
                {"type": "image", "source": {"data": "AAAA"}},
            ],
        }
    ]
    rec = RecordingLLM(tmp_path, Inner())
    assert rec.structured("extract", msgs, Answer).value == "ok [IBAN_1]"
    rec.tools("agent", msgs, [{"name": "search_policy"}])
    replay = RecordingLLM(tmp_path, None)
    assert replay.structured("extract", msgs, Answer).value == "ok [IBAN_1]"
    assert replay.tools("agent", msgs, [{"name": "search_policy"}]).text == "done"
    files = list(tmp_path.glob("*.json"))
    assert len(files) == 2 and "AAAA" not in "".join(f.read_text() for f in files)  # images by hash


def test_replay_miss_says_how_to_re_record(tmp_path):
    with pytest.raises(ReplayMiss, match="--record"):
        RecordingLLM(tmp_path, None).structured(
            "extract", [{"role": "user", "content": "new"}], Answer
        )


def test_a_recording_with_an_iban_is_refused(tmp_path):
    with pytest.raises(ValueError, match="IBAN"):
        RecordingLLM(tmp_path, Inner()).text("chat", [{"role": "user", "content": "x"}])
    assert not list(tmp_path.glob("*.json"))


def test_an_iban_is_allowed_only_in_the_answer_to_an_image_call(tmp_path):
    image = [{"role": "user", "content": [{"type": "image", "source": {"data": "AAAA"}}]}]
    RecordingLLM(tmp_path, Inner()).text("extract", image)
    (f,) = tmp_path.glob("*.json")
    record = json.loads(f.read_text())
    assert record["image_call"] is True and "AAAA" not in f.read_text()  # the request is not stored


def test_keys_are_stable_and_input_sensitive():
    k1 = call_key("structured", {"role": "extract", "messages": [{"content": "a"}]})
    assert k1 == call_key("structured", {"messages": [{"content": "a"}], "role": "extract"})
    assert k1 != call_key("structured", {"role": "extract", "messages": [{"content": "b"}]})


def test_embedder_records_rounded_vectors_and_replays(tmp_path):
    class E:
        dimensions = 3

        def embed_documents(self, texts):
            return [[0.1234567, 0.2, 0.3] for _ in texts]

        def embed_query(self, text):
            return [0.5, 0.5, 0.5]

    rec = RecordingEmbedder(tmp_path, E(), "m")
    assert rec.embed_documents(["a", "b"])[0] == [0.123457, 0.2, 0.3]
    rec.embed_query("q")
    replay = RecordingEmbedder(tmp_path, None, "m", 3)
    assert (
        replay.embed_query("q") == [0.5, 0.5, 0.5] and len(replay.embed_documents(["a", "b"])) == 2
    )
    assert json.loads(next(tmp_path.glob("*.json")).read_text())["kind"].startswith("embed-")


def test_replay_uses_the_pinned_models_not_the_settings(tmp_path):
    class S:
        embedding_model, embedding_dimensions = "e-1", 8

        def __init__(self, model):
            self.model = model

        def model_for(self, role):
            return f"{self.model}-{role}"

    with pytest.raises(ReplayMiss, match="--record"):
        pinned_models(tmp_path, S("x"), record=False)
    pinned_models(tmp_path, S("recorded"), record=True)
    pins = pinned_models(tmp_path, S("local-env"), record=False)
    assert pins["llm"]["extract"] == "recorded-extract" and pins["embedding_dimensions"] == 8
