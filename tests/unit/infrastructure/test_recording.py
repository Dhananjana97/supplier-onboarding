"""Recording and replaying LLM and embedding responses (T20, D-P9e)."""

import json

import pytest
from pydantic import BaseModel

from onboarding.domain.interfaces.llm import ToolTurn
from onboarding.infrastructure.llm.recording import (
    PinMismatch,
    RecordingEmbedder,
    RecordingLLM,
    ReplayMiss,
    call_key,
    pinned_models,
)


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
    with pytest.raises(ReplayMiss, match="--record-missing"):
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


class _Settings:
    embedding_model, embedding_dimensions = "e-1", 8

    def __init__(self, model):
        self.model = model

    def model_for(self, role):
        return f"{self.model}-{role}"


def test_record_missing_calls_the_provider_only_for_new_calls(tmp_path):
    old = [{"role": "user", "content": "recorded before"}]
    new = [{"role": "user", "content": "new prompt"}]
    RecordingLLM(tmp_path, Inner()).structured("gate", old, Answer)
    inner = Inner()
    rec = RecordingLLM(tmp_path, inner, missing_only=True)
    assert rec.structured("gate", old, Answer).value == "ok [IBAN_1]"
    assert inner.calls == 0  # answered from the file
    rec.structured("gate", new, Answer)
    assert inner.calls == 1 and len(list(tmp_path.glob("*.json"))) == 2
    assert RecordingLLM(tmp_path, None).structured("gate", new, Answer).value == "ok [IBAN_1]"


def test_record_missing_embedder_reuses_existing_vectors(tmp_path):
    class E:
        dimensions = 3

        def __init__(self):
            self.calls = 0

        def embed_query(self, text):
            self.calls += 1
            return [0.5, 0.5, 0.5]

    RecordingEmbedder(tmp_path, E(), "m").embed_query("q")
    inner = E()
    rec = RecordingEmbedder(tmp_path, inner, "m", missing_only=True)
    rec.embed_query("q")
    assert inner.calls == 0
    rec.embed_query("other")
    assert inner.calls == 1


def test_record_missing_keeps_the_pins(tmp_path):
    with pytest.raises(ReplayMiss, match="--record first"):
        pinned_models(tmp_path, _Settings("a"), record=True, missing_only=True)
    pinned_models(tmp_path, _Settings("pinned"), record=True)
    before = (tmp_path / "models.json").read_text()
    pins = pinned_models(tmp_path, _Settings("other"), record=True, missing_only=True)
    assert pins["llm"]["gate"] == "pinned-gate"  # LLM models are checked per call, not here
    assert (tmp_path / "models.json").read_text() == before  # never rewritten
    other_embedding = _Settings("pinned")
    other_embedding.embedding_model = "e-2"
    with pytest.raises(PinMismatch, match="embeddings"):
        pinned_models(tmp_path, other_embedding, record=True, missing_only=True)


def test_record_missing_refuses_a_new_call_on_another_model(tmp_path):
    def pinned(role):
        return "sonnet" if role == "extract" else "haiku"

    def live(role):
        return "haiku"

    msgs = [{"role": "user", "content": "x"}]
    rec = RecordingLLM(tmp_path, Inner(), pinned, missing_only=True, live_model_of=live)
    rec.structured("gate", msgs, Answer)  # same model: recorded
    with pytest.raises(PinMismatch, match="'extract'"):
        rec.structured("extract", msgs, Answer)
    RecordingLLM(tmp_path, Inner(), pinned).structured("extract", msgs, Answer)  # full record
    assert rec.structured("extract", msgs, Answer).value  # now recorded: replayed, no check
