"""The LLM contract (T3, T53). Callers name a *role*, never a model; config maps roles to models."""

from dataclasses import dataclass
from typing import Any, Literal, Protocol, TypeVar

from pydantic import BaseModel

# Where each LLM call is used. Each role has its own model setting (T53).
LLMRole = Literal["gate", "classify", "extract", "agent", "chat"]

T = TypeVar("T", bound=BaseModel)

Message = dict[str, Any]  # {"role": "user" | "assistant", "content": str | list[content blocks]}


@dataclass(frozen=True)
class ToolTurn:
    """One model turn with tools available (D-P6f). `content` holds plain dicts:
    {"type": "text", "text": ...} and {"type": "tool_use", "id": ..., "name": ..., "input": {...}}."""

    stop_reason: str
    content: list[dict[str, Any]]

    @property
    def tool_calls(self) -> list[dict[str, Any]]:
        return [b for b in self.content if b["type"] == "tool_use"]

    @property
    def text(self) -> str:
        return "".join(b["text"] for b in self.content if b["type"] == "text")


class LLM(Protocol):
    """Raises `LLMError` (or `LLMRefusal`) from `domain.exceptions` when there is no usable answer."""

    def text(
        self, role: LLMRole, messages: list[Message], *, system: str = "", max_tokens: int = 4096
    ) -> str: ...

    def structured(
        self,
        role: LLMRole,
        messages: list[Message],
        schema: type[T],
        *,
        system: str = "",
        max_tokens: int = 16000,
    ) -> T: ...

    def tools(
        self,
        role: LLMRole,
        messages: list[Message],
        tools: list[dict[str, Any]],
        *,
        system: str = "",
        max_tokens: int = 4096,
    ) -> ToolTurn: ...
