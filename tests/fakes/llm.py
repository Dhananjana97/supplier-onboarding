"""FakeLLM answers from a queue of canned replies per role and records every call, so a test can
check which model role was used and what was sent. No network, deterministic."""

from collections import defaultdict, deque
from typing import Any

from onboarding.domain.exceptions import LLMError


class FakeLLM:
    def __init__(self) -> None:
        self._replies: dict[str, deque[Any]] = defaultdict(deque)
        self.calls: list[dict[str, Any]] = []

    def queue(self, role: str, *replies: Any) -> "FakeLLM":
        """Queue replies for a role: a str for text(), a pydantic model for structured(),
        or an exception instance to raise."""
        self._replies[role].extend(replies)
        return self

    def _next(self, role: str) -> Any:
        if not self._replies[role]:
            raise LLMError(f"FakeLLM: no reply queued for role {role!r}")
        reply = self._replies[role].popleft()
        if isinstance(reply, BaseException):
            raise reply
        return reply

    def text(self, role, messages, *, system: str = "", max_tokens: int = 4096) -> str:
        self.calls.append({"kind": "text", "role": role, "messages": messages, "system": system})
        reply = self._next(role)
        if not isinstance(reply, str):
            raise TypeError(f"FakeLLM: queued reply for text() must be str, got {type(reply)}")
        return reply

    def structured(self, role, messages, schema, *, system: str = "", max_tokens: int = 16000):
        self.calls.append(
            {
                "kind": "structured",
                "role": role,
                "messages": messages,
                "system": system,
                "schema": schema,
            }
        )
        reply = self._next(role)
        if not isinstance(reply, schema):
            raise TypeError(
                f"FakeLLM: queued reply is {type(reply).__name__}, expected {schema.__name__}"
            )
        return reply


def onboarding_llm() -> FakeLLM:
    """A FakeLLM whose gate answers "onboarding" once, for tests that start from an onboarding email."""
    from onboarding.domain.rules.intake.gate import GateAnswer, LlmGateDecision

    return FakeLLM().queue(
        "gate", LlmGateDecision(decision=GateAnswer.ONBOARDING, reason="Registration documents")
    )
