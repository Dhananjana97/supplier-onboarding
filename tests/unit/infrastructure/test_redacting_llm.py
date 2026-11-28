"""RedactingLLM: no IBAN leaves in text, tool calls or streams; answers restored (T71, T72)."""

import pytest
from pydantic import BaseModel

from onboarding.domain.exceptions import LLMError
from onboarding.domain.interfaces.llm import ToolTurn
from onboarding.infrastructure.llm.redacting import RedactingLLM, RedactionBlocked


class Echo(BaseModel):
    value: str


class SpyLLM:
    def __init__(self, reply="ok"):
        self.reply = reply
        self.seen: list = []

    def text(self, role, messages, *, system="", max_tokens=4096):
        self.seen.append((system, messages))
        return self.reply

    def structured(self, role, messages, schema, *, system="", max_tokens=16000):
        self.seen.append((system, messages))
        return schema(value=self.reply)


class ToolSpy:
    def __init__(self, turns):
        self.turns = list(turns)
        self.seen = []

    def tools(self, role, messages, tools, *, system="", max_tokens=0):
        self.seen.append(messages)
        return self.turns.pop(0)

    def structured(self, role, messages, schema, *, system="", max_tokens=0):
        self.seen.append(messages)
        return schema(findings=[], summary="done")


class StreamSpy:
    def __init__(self, chunks):
        self.chunks = chunks
        self.seen = None

    def stream(self, role, messages, *, system="", max_tokens=0, tools=None):
        self.seen = (system, messages, tools)
        yield from self.chunks


def test_redacting_llm_never_sends_an_iban_and_restores_the_answer():
    spy = SpyLLM(reply="IBAN is [IBAN_1]")
    llm = RedactingLLM(spy)
    image = {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/png", "data": "AAA"},
    }
    out = llm.structured(
        "extract",
        [
            {
                "role": "user",
                "content": [{"type": "text", "text": "IBAN NL61 NHVB 0417 2905 31"}, image],
            }
        ],
        Echo,
        system="Known account NL61NHVB0417290531",
    )
    # one placeholder per IBAN; restored to the first spelling seen (here: the system prompt's)
    assert out.value == "IBAN is NL61NHVB0417290531"
    system, messages = spy.seen[0]
    assert "[IBAN_1]" in system and "NHVB" not in system
    assert messages[0]["content"][0]["text"] == "IBAN [IBAN_1]"
    assert messages[0]["content"][1] == image  # images pass through (R49b gap)
    assert llm.text("gate", [{"role": "user", "content": "pay NL61 NHVB 0417 2905 31"}]) == (
        "IBAN is NL61 NHVB 0417 2905 31"
    )


def test_redacting_llm_blocks_a_call_that_still_holds_an_iban():
    spy = SpyLLM()
    with pytest.raises(RedactionBlocked) as e:
        RedactingLLM(spy).text("chat", [{"role": "user", "content": "NL61-NHVB-0417-2905-31"}])
    assert isinstance(e.value, LLMError) and spy.seen == []


def test_tool_results_and_inputs_are_redacted_and_restored():
    spy = ToolSpy(
        [
            ToolTurn(
                "tool_use",
                [{"type": "tool_use", "id": "t1", "name": "x", "input": {"q": "[IBAN_1]"}}],
            )
        ]
    )
    messages = [
        {"role": "user", "content": "check NL61 NHVB 0417 2905 31"},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "t0", "name": "x", "input": {"q": "NL61NHVB0417290531"}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t0", "content": '{"iban": "NL61 NHVB 0417 2905 31"}'}]},
    ]  # fmt: skip
    turn = RedactingLLM(spy).tools("agent", messages, [])
    sent = str(spy.seen[0])
    assert "NHVB" not in sent and sent.count("[IBAN_1]") == 3
    assert turn.tool_calls[0]["input"] == {"q": "NL61 NHVB 0417 2905 31"}  # restored for the tool


def test_tool_call_with_an_unredactable_iban_is_blocked():
    spy = ToolSpy([])
    with pytest.raises(RedactionBlocked):
        RedactingLLM(spy).tools(
            "agent", [{"role": "user", "content": "NL61-NHVB-0417-2905-31"}], []
        )
    assert spy.seen == []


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
