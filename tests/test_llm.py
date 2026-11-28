from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from onboarding.infrastructure.config import Settings
from onboarding.infrastructure.llm.client import AnthropicLLM, LLMError, LLMRefusal
from onboarding.infrastructure.llm.embeddings import VoyageEmbedder


class Answer(BaseModel):
    value: str


class FakeMessages:
    def __init__(self, response):
        self.response = response
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.response

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


def _llm(response) -> tuple[AnthropicLLM, FakeMessages]:
    messages = FakeMessages(response)
    return AnthropicLLM(
        Settings(_env_file=None), client=SimpleNamespace(messages=messages)
    ), messages


def _text_response(text, stop_reason="end_turn"):
    return SimpleNamespace(
        stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)]
    )


def test_text_uses_model_for_role_and_joins_text_blocks():
    llm, fake = _llm(_text_response("hello"))
    assert llm.text("gate", [{"role": "user", "content": "hi"}], system="sys") == "hello"
    assert fake.calls[0]["model"] == "claude-haiku-5-5"
    assert fake.calls[0]["system"] == "sys"


def test_structured_returns_parsed_model():
    response = SimpleNamespace(stop_reason="end_turn", parsed_output=Answer(value="42"))
    llm, fake = _llm(response)
    out = llm.structured("extract", [{"role": "user", "content": "q"}], Answer)
    assert out == Answer(value="42")
    assert fake.calls[0]["model"] == "claude-sonnet-5-5"
    assert fake.calls[0]["output_format"] is Answer


def test_refusal_raises():
    llm, _ = _llm(_text_response("", stop_reason="refusal"))
    with pytest.raises(LLMRefusal):
        llm.text("chat", [{"role": "user", "content": "x"}])


def test_truncated_output_raises():
    llm, _ = _llm(_text_response("partial", stop_reason="max_tokens"))
    with pytest.raises(LLMError):
        llm.text("chat", [{"role": "user", "content": "x"}])


def test_missing_structured_output_raises():
    llm, _ = _llm(SimpleNamespace(stop_reason="end_turn", parsed_output=None))
    with pytest.raises(LLMError):
        llm.structured("extract", [{"role": "user", "content": "q"}], Answer)


class FakeVoyage:
    def __init__(self, dims):
        self.dims = dims
        self.calls: list[dict] = []

    def embed(self, texts, **kwargs):
        self.calls.append({"n": len(texts), **kwargs})
        return SimpleNamespace(embeddings=[[0.0] * self.dims for _ in texts])


def test_embed_documents_batches_and_sets_dimensions():
    fake = FakeVoyage(1024)
    emb = VoyageEmbedder(Settings(_env_file=None), client=fake)
    vectors = emb.embed_documents([f"t{i}" for i in range(300)])
    assert len(vectors) == 300
    assert [c["n"] for c in fake.calls] == [128, 128, 44]
    assert all(c["input_type"] == "document" and c["output_dimension"] == 1024 for c in fake.calls)


def test_embed_query_uses_query_input_type():
    fake = FakeVoyage(1024)
    VoyageEmbedder(Settings(_env_file=None), client=fake).embed_query("q")
    assert fake.calls[0]["input_type"] == "query"


def test_wrong_dimension_is_rejected():
    emb = VoyageEmbedder(Settings(_env_file=None), client=FakeVoyage(512))
    with pytest.raises(ValueError):
        emb.embed_query("q")


def test_empty_document_list():
    assert (
        VoyageEmbedder(Settings(_env_file=None), client=FakeVoyage(1024)).embed_documents([]) == []
    )
