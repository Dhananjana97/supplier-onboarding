import pytest
from pydantic import BaseModel

from onboarding.infrastructure.llm.client import LLMError, LLMRefusal


class Answer(BaseModel):
    value: str


def test_fake_llm_returns_queued_replies_in_order_and_records_calls(fake_llm):
    fake_llm.queue("gate", "yes", "no")
    assert fake_llm.text("gate", [{"role": "user", "content": "a"}]) == "yes"
    assert fake_llm.text("gate", [{"role": "user", "content": "b"}], system="s") == "no"
    assert [c["role"] for c in fake_llm.calls] == ["gate", "gate"]
    assert fake_llm.calls[1]["system"] == "s"


def test_fake_llm_structured_checks_schema(fake_llm):
    fake_llm.queue("extract", Answer(value="42"))
    assert fake_llm.structured("extract", [], Answer) == Answer(value="42")
    fake_llm.queue("extract", "not a model")
    with pytest.raises(TypeError):
        fake_llm.structured("extract", [], Answer)


def test_fake_llm_raises_queued_exception_and_when_empty(fake_llm):
    fake_llm.queue("chat", LLMRefusal("no"))
    with pytest.raises(LLMRefusal):
        fake_llm.text("chat", [])
    with pytest.raises(LLMError):
        fake_llm.text("chat", [])


def test_fake_embedder_is_deterministic_normalised_and_sized(fake_embedder):
    a1, a2 = fake_embedder.embed_documents(["alpha", "alpha"])
    b = fake_embedder.embed_query("beta")
    assert a1 == a2 and a1 != b
    assert len(b) == 1536
    assert abs(sum(x * x for x in a1) - 1.0) < 1e-9
