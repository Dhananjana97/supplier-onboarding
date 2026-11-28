"""Case chat (R43, D-P7g–j, P4): the officer asks a question; the Phase 6 graph runs with the chat
prompt and the same tools, then the answer is streamed with IBAN placeholders restored, its
citations checked, and saved with its own LangSmith trace."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from onboarding.application.agent.graph import AgentFailed, stream_tool_loop
from onboarding.application.agent.prompts import prompt
from onboarding.application.agent.tools import ToolContext, all_tools
from onboarding.application.queries.interfaces import KnowledgeSearch
from onboarding.application.use_cases.stages.verify_request import summary_for
from onboarding.domain.entities import ChatMessage, OnboardingRequest
from onboarding.domain.enums import ChatRole, KbKind
from onboarding.domain.interfaces.embedder import Embedder
from onboarding.domain.interfaces.llm import LLM
from onboarding.domain.interfaces.unit_of_work import UnitOfWork
from onboarding.domain.rules.review.chat_citations import check_citations

HISTORY = 10  # D-P7j: last 10 messages


class ChatError(ValueError):
    pass


def ask(uow: UnitOfWork, request_id: uuid.UUID, question: str) -> uuid.UUID:
    with uow:
        if uow.requests.get(request_id) is None:
            raise ChatError("Request not found")
        if not question.strip():
            raise ChatError("Type a question")
        message = ChatMessage(
            request_id=request_id, role=ChatRole.OFFICER, content=question.strip()
        )
        uow.chat.add(message)
        uow.commit()
    return message.id


def _context(uow: UnitOfWork, request: OnboardingRequest) -> str:
    lines = [summary_for(uow, request.id), "", "## Queue and confidence"]
    lines.append(f"- queue: {request.status.value}; confidence {request.confidence_score} "
                 f"({request.confidence_level.value if request.confidence_level else '-'})")  # fmt: skip
    lines += [f"- {r}" for r in request.confidence_reasons or []]
    lines.append("\n## Officer decisions")
    decisions = uow.decisions.for_request(request.id)
    lines += [f"- {d.action.value} by {d.officer}: {d.note or ''}" for d in decisions] or [
        "- none yet"
    ]
    return "\n".join(lines)


def _history(uow: UnitOfWork, request_id: uuid.UUID, up_to: ChatMessage) -> list[dict[str, Any]]:
    rows = [m for m in uow.chat.for_request(request_id) if m.created_at <= up_to.created_at]
    rows = rows[-HISTORY:]
    messages: list[dict[str, Any]] = []
    for m in rows:  # merge same-role neighbours so roles alternate
        role = "user" if m.role is ChatRole.OFFICER else "assistant"
        if messages and messages[-1]["role"] == role:
            messages[-1]["content"] += "\n\n" + m.content
        else:
            messages.append({"role": role, "content": m.content})
    while messages and messages[0]["role"] != "user":
        messages.pop(0)
    return messages


@contextmanager
def _trace(request_id: uuid.UUID):
    from langsmith import trace
    from langsmith.utils import tracing_is_enabled

    if not tracing_is_enabled():
        yield None
        return
    with trace("case_chat", run_type="chain", inputs={"request_id": str(request_id)}) as run:
        try:
            url = run.get_url()
        except Exception:  # noqa: BLE001 - a missing link must not stop the answer
            url = None
        yield url


def answer(
    uow: UnitOfWork,
    request_id: uuid.UUID,
    message_id: uuid.UUID,
    *,
    llm: LLM,
    embedder: Embedder,
    search: KnowledgeSearch,
) -> Iterator[dict[str, Any]]:
    """Yields events: {"type": "tool", ...} per tool call, {"type": "text", "text"} chunks, then
    {"type": "done", "message_id", "content", "citations", "unverified"} or {"type": "error"}."""
    with uow:
        yield from _answer(uow, request_id, message_id, llm=llm, embedder=embedder, search=search)


def _answer(
    uow: UnitOfWork,
    request_id: uuid.UUID,
    message_id: uuid.UUID,
    *,
    llm: LLM,
    embedder: Embedder,
    search: KnowledgeSearch,
) -> Iterator[dict[str, Any]]:
    request = uow.requests.get(request_id)
    question = uow.chat.get(message_id)
    if request is None or question is None or question.request_id != request_id:
        yield {"type": "error", "error": "Question not found"}
        return
    system = f"{prompt('chat')}\n\n# The case\n{_context(uow, request)}"
    tools = all_tools()
    messages = _history(uow, request_id, question)

    with _trace(request_id) as trace_url:
        loop = stream_tool_loop(
            messages, system, llm, tools, ToolContext(uow, embedder, search), role="chat"
        )
        try:
            while True:  # each search reaches the officer as soon as it has run
                try:
                    entry = next(loop)
                except StopIteration as stop:
                    state = stop.value
                    break
                yield {"type": "tool", **entry}
        except AgentFailed as e:
            yield {"type": "error", "error": f"The assistant could not answer: {e}"}
            return
        convo = state["messages"]
        if convo and convo[-1]["role"] == "assistant":
            convo = convo[:-1]  # the final answer is generated again, streamed
        definitions = [t.definition() for t in tools.values()]
        parts: list[str] = []
        try:
            for chunk in llm.stream(
                "chat", convo, system=system, max_tokens=2000, tools=definitions
            ):
                parts.append(chunk)
                yield {"type": "text", "text": chunk}
        except Exception as e:  # noqa: BLE001
            yield {"type": "error", "error": f"The answer stopped: {type(e).__name__}: {e}"}
            return

    policy = {c.ref: c.title for c in uow.knowledge.chunks(KbKind.POLICY_SECTION)}
    suppliers = {str(s.id): s.name for s in uow.suppliers.all()}
    files = {a.filename for a in uow.requests.attachments(request_id)}
    checked = check_citations("".join(parts), policy, suppliers, files)
    reply = ChatMessage(
        request_id=request_id, role=ChatRole.ASSISTANT, content=checked.content,
        citations=checked.citations, unverified=checked.unverified, langsmith_trace_url=trace_url,
    )  # fmt: skip
    uow.chat.add(reply)
    uow.commit()
    yield {"type": "done", "message_id": str(reply.id), "content": checked.content,
           "citations": checked.citations, "unverified": checked.unverified}  # fmt: skip
