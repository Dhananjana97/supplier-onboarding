from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from onboarding.domain.exceptions import LLMError, LLMRefusal
from onboarding.infrastructure.config import Settings
from onboarding.infrastructure.llm.client import AnthropicLLM
from onboarding.infrastructure.llm.embeddings import OpenAIEmbedder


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


class FakeOpenAIEmbeddings:
    def __init__(self, dims):
        self.dims = dims
        self.calls: list[dict] = []

    def create(self, *, model, input, dimensions):
        self.calls.append({"n": len(input), "model": model, "dimensions": dimensions})
        data = [SimpleNamespace(index=i, embedding=[0.0] * self.dims) for i in range(len(input))]
        return SimpleNamespace(data=list(reversed(data)))  # out of order on purpose


def _embedder(dims=1536):
    fake = FakeOpenAIEmbeddings(dims)
    return OpenAIEmbedder(Settings(_env_file=None), client=SimpleNamespace(embeddings=fake)), fake


def test_embed_documents_batches_and_sets_model_and_dimensions():
    emb, fake = _embedder()
    vectors = emb.embed_documents([f"t{i}" for i in range(600)])
    assert len(vectors) == 600
    assert [c["n"] for c in fake.calls] == [256, 256, 88]
    assert all(
        c["model"] == "text-embedding-3-small" and c["dimensions"] == 1536 for c in fake.calls
    )


def test_embed_query_returns_one_vector():
    emb, _ = _embedder()
    assert len(emb.embed_query("q")) == 1536


def test_wrong_dimension_is_rejected():
    emb, _ = _embedder(dims=512)
    with pytest.raises(ValueError):
        emb.embed_query("q")


def test_empty_document_list():
    emb, fake = _embedder()
    assert emb.embed_documents([]) == [] and fake.calls == []


def test_traced_inputs_drop_image_data_but_keep_text():
    from onboarding.infrastructure.llm.client import _strip_images

    msg = {"messages": [{"role": "user", "content": [
        {"type": "text", "text": "[IBAN_1]"},
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}},
    ]}]}  # fmt: skip
    out = _strip_images(msg)
    assert out["messages"][0]["content"][0] == {"type": "text", "text": "[IBAN_1]"}
    assert out["messages"][0]["content"][1] == {
        "type": "image",
        "source": "[image omitted from trace]",
    }
