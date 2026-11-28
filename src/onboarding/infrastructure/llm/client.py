"""LLM access behind a small interface, so the provider and models are set by config (T3, T53).

Callers name a *role* ("gate", "classify", "extract", "agent", "chat"), never a model.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol, TypeVar

import anthropic
from pydantic import BaseModel

from onboarding.infrastructure.config import LLMRole, Settings, get_settings

T = TypeVar("T", bound=BaseModel)

Message = dict[str, Any]  # {"role": "user" | "assistant", "content": str | list[content blocks]}


class LLMError(Exception):
    """The LLM call did not produce a usable answer."""


class LLMRefusal(LLMError):
    """The model declined the request (stop_reason == "refusal")."""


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


def _strip_images(value: Any) -> Any:
    """Traced inputs keep text (already redacted, T72) but not image data (size; R49b gap)."""
    if isinstance(value, dict):
        if value.get("type") == "image":
            return {"type": "image", "source": "[image omitted from trace]"}
        return {k: _strip_images(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_strip_images(v) for v in value]
    return value


class AnthropicLLM:
    def __init__(self, settings: Settings, client: Any | None = None):
        self._settings = settings
        traced = client is None and settings.langsmith_tracing
        if client is None:
            client = anthropic.Anthropic(api_key=settings.anthropic_api_key or None)
        self._client = client
        self._create = client.messages.create
        self._parse = client.messages.parse
        self._stream = self._stream_impl
        if traced:  # T5, D-P6j: trace create (text, tools) AND parse (structured) calls
            from langsmith import traceable

            settings.export_tracing_env()  # T59: LangSmith reads only os.environ
            options = {
                "run_type": "llm",
                "process_inputs": _strip_images,
                "metadata": {"ls_provider": "anthropic"},
            }
            self._create = traceable(name="anthropic.messages.create", **options)(self._create)
            self._parse = traceable(name="anthropic.messages.parse", **options)(self._parse)
            self._stream = traceable(
                name="anthropic.messages.stream", reduce_fn="".join, **options
            )(self._stream)

    def _check(self, response: Any) -> None:
        if response.stop_reason == "refusal":
            raise LLMRefusal(str(getattr(response, "stop_details", None) or "refused"))
        if response.stop_reason == "max_tokens":
            raise LLMError("response cut off at max_tokens")

    def text(
        self, role: LLMRole, messages: list[Message], *, system: str = "", max_tokens: int = 4096
    ) -> str:
        kwargs: dict[str, Any] = {}
        if system:
            kwargs["system"] = system
        response = self._create(
            model=self._settings.model_for(role),
            max_tokens=max_tokens,
            messages=messages,
            **kwargs,
        )
        self._check(response)
        return "".join(b.text for b in response.content if b.type == "text")

    def structured(
        self,
        role: LLMRole,
        messages: list[Message],
        schema: type[T],
        *,
        system: str = "",
        max_tokens: int = 16000,
    ) -> T:
        kwargs: dict[str, Any] = {}
        if system:
            kwargs["system"] = system
        response = self._parse(
            model=self._settings.model_for(role),
            max_tokens=max_tokens,
            messages=messages,
            output_format=schema,
            **kwargs,
        )
        self._check(response)
        parsed = response.parsed_output
        if parsed is None:
            raise LLMError("no structured output returned")
        return parsed

    def tools(
        self,
        role: LLMRole,
        messages: list[Message],
        tools: list[dict[str, Any]],
        *,
        system: str = "",
        max_tokens: int = 4096,
    ) -> ToolTurn:
        """One turn with tool definitions ({name, description, input_schema}); the caller runs
        the tools and sends tool_result blocks back (D-P6f)."""
        kwargs: dict[str, Any] = {"system": system} if system else {}
        response = self._create(
            model=self._settings.model_for(role),
            max_tokens=max_tokens,
            messages=messages,
            tools=tools,
            **kwargs,
        )
        self._check(response)
        content: list[dict[str, Any]] = []
        for b in response.content:
            if b.type == "text":
                content.append({"type": "text", "text": b.text})
            elif b.type == "tool_use":
                content.append({"type": "tool_use", "id": b.id, "name": b.name, "input": b.input})
        return ToolTurn(response.stop_reason, content)

    def stream(
        self,
        role: LLMRole,
        messages: list[Message],
        *,
        system: str = "",
        max_tokens: int = 4096,
        tools: list[dict[str, Any]] | None = None,
    ) -> Iterator[str]:
        """Text deltas as they arrive (D-P7g). `tools` are only given so a conversation holding
        earlier tool calls is valid; the model may not call them here (tool_choice none)."""
        kwargs: dict[str, Any] = {"system": system} if system else {}
        if tools:
            kwargs |= {"tools": tools, "tool_choice": {"type": "none"}}
        return self._stream(
            model=self._settings.model_for(role), max_tokens=max_tokens, messages=messages, **kwargs
        )

    def _stream_impl(self, **kwargs: Any) -> Iterator[str]:
        with self._client.messages.stream(**kwargs) as stream:
            yield from stream.text_stream
            final = stream.get_final_message()
        self._check(final)


@lru_cache
def get_llm() -> LLM:
    """The LLM every use case gets: the provider client wrapped in IBAN redaction (T72)."""
    from onboarding.infrastructure.llm.redacting import RedactingLLM

    settings = get_settings()
    if settings.llm_provider == "anthropic":
        return RedactingLLM(AnthropicLLM(settings))
    raise ValueError(f"unknown LLM provider: {settings.llm_provider}")
