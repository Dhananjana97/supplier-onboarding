"""The LangGraph tool loop: tools, tool errors, turn limit, LLM errors (D-P6f–h)."""

import pytest

from onboarding.application.agent.graph import MAX_TURNS, AgentFailed, run_agent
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
