"""Verification agent (D-P6d/f/g/h): a small LangGraph StateGraph — model node → tool node →
loop, at most MAX_TURNS model turns — over the redacted `LLM.tools()` call, then one final
structured answer (AgentAnswer). Tool errors go back to the model as tool results."""

import json
from collections.abc import Generator
from dataclasses import dataclass, field
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from onboarding.application.agent.prompts import prompt
from onboarding.application.agent.tools import Tool, ToolContext
from onboarding.domain.interfaces.llm import LLM
from onboarding.domain.rules.verification.agent_findings import AgentAnswer

MAX_TURNS = 6  # D-P6g


class AgentFailed(Exception):
    """The agent did not finish (turn limit, LLM error, refusal, blocked by redaction)."""


class AgentState(TypedDict):
    messages: list[dict[str, Any]]
    turns: int
    tool_log: list[dict[str, Any]]
    over_limit: bool


@dataclass
class AgentRun:
    answer: AgentAnswer
    tool_log: list[dict[str, Any]] = field(default_factory=list)
    turns: int = 0


def _summarise(result: Any) -> list[dict[str, Any]]:
    """What the live view shows per retrieved item (P5): citation, title, score."""
    if not isinstance(result, list):
        return []
    return [
        {k: r.get(k) for k in ("ref", "supplier_id", "title", "name", "score") if k in r}
        for r in result
        if isinstance(r, dict)
    ]


def run_tool_loop(
    messages: list[dict[str, Any]],
    system: str,
    llm: LLM,
    tools: dict[str, Tool],
    context: ToolContext,
    role: str = "agent",
) -> AgentState:
    """The shared graph run to the end; returns the final state. Raises AgentFailed."""
    loop = stream_tool_loop(messages, system, llm, tools, context, role)
    while True:
        try:
            next(loop)
        except StopIteration as stop:
            return stop.value


def stream_tool_loop(
    messages: list[dict[str, Any]],
    system: str,
    llm: LLM,
    tools: dict[str, Tool],
    context: ToolContext,
    role: str = "agent",
) -> Generator[dict[str, Any], None, AgentState]:
    """The shared graph (P4: one graph, two prompts): model node → tool node → loop, at most
    MAX_TURNS model turns. Yields each tool-log entry as soon as its tool node finishes (the
    chat shows searches live), then returns the final state. Raises AgentFailed on an error or
    the turn limit."""
    definitions = [t.definition() for t in tools.values()]

    def model_node(state: AgentState) -> AgentState:
        turn = llm.tools(role, state["messages"], definitions, system=system, max_tokens=4000)
        new_messages = [*state["messages"], {"role": "assistant", "content": turn.content}]
        turns = state["turns"] + 1
        over = bool(turn.tool_calls) and turns >= MAX_TURNS
        return {**state, "messages": new_messages, "turns": turns, "over_limit": over}

    def tool_node(state: AgentState) -> AgentState:
        results, log = [], list(state["tool_log"])
        for call in state["messages"][-1]["content"]:
            if call["type"] != "tool_use":
                continue
            entry: dict[str, Any] = {"tool": call["name"], "input": call["input"]}
            try:
                output = tools[call["name"]].call(context, call["input"])
                entry["results"] = _summarise(output)
                payload, is_error = json.dumps(output, default=str), False
            except Exception as e:  # noqa: BLE001 - tool errors go back to the model
                entry["error"] = f"{type(e).__name__}: {e}"
                payload, is_error = json.dumps({"error": entry["error"]}), True
            log.append(entry)
            results.append({
                "type": "tool_result", "tool_use_id": call["id"], "content": payload,
                "is_error": is_error,
            })  # fmt: skip
        return {
            **state,
            "messages": [*state["messages"], {"role": "user", "content": results}],
            "tool_log": log,
        }

    def after_model(state: AgentState) -> str:
        if state["over_limit"]:
            return "limit"
        last = state["messages"][-1]["content"]
        return "tools" if any(b["type"] == "tool_use" for b in last) else "done"

    graph = StateGraph(AgentState)
    graph.add_node("model", model_node)
    graph.add_node("tools", tool_node)
    graph.set_entry_point("model")
    graph.add_conditional_edges("model", after_model, {"tools": "tools", "done": END, "limit": END})
    graph.add_edge("tools", "model")
    start: AgentState = {"messages": messages, "turns": 0, "tool_log": [], "over_limit": False}
    state, shown = start, 0
    try:
        for state in graph.compile().stream(
            start, {"recursion_limit": MAX_TURNS * 2 + 2}, stream_mode="values"
        ):
            new, shown = state["tool_log"][shown:], len(state["tool_log"])
            yield from new
    except Exception as e:
        raise AgentFailed(f"{type(e).__name__}: {e}") from e
    if state["over_limit"]:
        raise AgentFailed(f"stopped after {MAX_TURNS} model turns without a final answer")
    return state


def run_agent(
    case_summary: str, llm: LLM, tools: dict[str, Tool], context: ToolContext
) -> AgentRun:
    system = prompt("agent")
    state = run_tool_loop([{"role": "user", "content": case_summary}], system, llm, tools, context)
    final_request = {
        "role": "user",
        "content": "Give your final answer now: the new findings (or none) and a short summary.",
    }
    try:
        answer = llm.structured(
            "agent", [*state["messages"], final_request], AgentAnswer, system=system,
            max_tokens=4000,
        )  # fmt: skip
    except Exception as e:
        raise AgentFailed(f"final answer failed: {type(e).__name__}: {e}") from e
    return AgentRun(answer, state["tool_log"], state["turns"])
