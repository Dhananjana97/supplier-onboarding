"""The LangGraph tool loop: tools, tool errors, turn limit, LLM errors (D-P6f–h)."""

import pytest

from onboarding.application.agent.graph import (
    MAX_TURNS,
    AgentFailed,
    run_agent,
    run_tool_loop,
    stream_tool_loop,
)
from onboarding.application.agent.tools import Tool, ToolContext
from onboarding.domain.interfaces.llm import ToolTurn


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


class EchoInput(__import__("pydantic").BaseModel):
    query: str


def _echo_tool(fail=False):
    def run(ctx, args):
        if fail:
            raise RuntimeError("rate limited")
        return [{"ref": "§5", "title": "Duplicate suppliers", "text": "...", "score": 0.03}]

    return {"search_policy": Tool("search_policy", "search", EchoInput, run)}


def _call(i):
    return ToolTurn(
        "tool_use",
        [{"type": "tool_use", "id": f"t{i}", "name": "search_policy", "input": {"query": "dup"}}],
    )


def test_agent_loops_through_tools_then_answers():
    spy = ToolSpy([_call(1), ToolTurn("end_turn", [{"type": "text", "text": "done"}])])
    run = run_agent("case", spy, _echo_tool(), ToolContext(None, None, None))
    assert run.turns == 2 and run.answer.summary == "done"
    assert run.tool_log == [{"tool": "search_policy", "input": {"query": "dup"},
                             "results": [{"ref": "§5", "title": "Duplicate suppliers", "score": 0.03}]}]  # fmt: skip
    tool_result = spy.seen[1][-1]["content"][0]
    assert tool_result["type"] == "tool_result" and tool_result["tool_use_id"] == "t1"


def test_tool_errors_go_back_to_the_model():
    spy = ToolSpy([_call(1), ToolTurn("end_turn", [])])
    run = run_agent("case", spy, _echo_tool(fail=True), ToolContext(None, None, None))
    assert "rate limited" in run.tool_log[0]["error"]
    assert spy.seen[1][-1]["content"][0]["is_error"] is True


def test_turn_limit_is_an_agent_failure():
    spy = ToolSpy([_call(i) for i in range(MAX_TURNS + 1)])
    with pytest.raises(AgentFailed, match="6 model turns"):
        run_agent("case", spy, _echo_tool(), ToolContext(None, None, None))


def test_llm_error_is_an_agent_failure():
    class Broken:
        def tools(self, *a, **k):
            raise RuntimeError("overloaded")

    with pytest.raises(AgentFailed, match="overloaded"):
        run_agent("case", Broken(), _echo_tool(), ToolContext(None, None, None))


# ── streaming (the chat shows each search as it runs) ─────────────────────────


def _drain(loop):
    entries = []
    while True:
        try:
            entries.append(next(loop))
        except StopIteration as stop:
            return entries, stop.value


def _end():
    return ToolTurn("end_turn", [{"type": "text", "text": "done"}])


def test_stream_yields_each_search_before_the_next_model_turn():
    spy = ToolSpy([_call(1), _call(2), _end()])
    loop = stream_tool_loop([{"role": "user", "content": "q"}], "", spy, _echo_tool(),
                            ToolContext(None, None, None))  # fmt: skip
    first = next(loop)
    assert first["tool"] == "search_policy" and first["results"][0]["ref"] == "§5"
    assert len(spy.seen) == 1  # the second model turn has not run yet
    second = next(loop)
    assert second["tool"] == "search_policy" and len(spy.seen) == 2


def test_stream_returns_the_same_final_state_as_run_tool_loop():
    messages = [{"role": "user", "content": "q"}]
    turns = [_call(1), _call(2), _end()]
    entries, streamed = _drain(stream_tool_loop(
        messages, "", ToolSpy(turns), _echo_tool(), ToolContext(None, None, None)
    ))  # fmt: skip
    state = run_tool_loop(messages, "", ToolSpy(turns), _echo_tool(), ToolContext(None, None, None))
    assert entries == streamed["tool_log"] == state["tool_log"] and len(entries) == 2
    assert streamed["turns"] == state["turns"] == 3
    assert streamed["messages"] == state["messages"]


def test_stream_raises_agent_failed_on_the_turn_limit_and_on_llm_errors():
    spy = ToolSpy([_call(i) for i in range(MAX_TURNS + 1)])
    with pytest.raises(AgentFailed, match="6 model turns"):
        _drain(stream_tool_loop([], "", spy, _echo_tool(), ToolContext(None, None, None)))

    class Broken:
        def tools(self, *a, **k):
            raise RuntimeError("overloaded")

    with pytest.raises(AgentFailed, match="overloaded"):
        _drain(stream_tool_loop([], "", Broken(), _echo_tool(), ToolContext(None, None, None)))
