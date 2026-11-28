"""LLM access behind a small interface, so the provider and models are set by config (T3, T53).

Callers name a *role* ("gate", "classify", "extract", "agent", "chat"), never a model.
"""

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


class AnthropicLLM:
    def __init__(self, settings: Settings, client: Any | None = None):
        self._settings = settings
        if client is None:
            client = anthropic.Anthropic(api_key=settings.anthropic_api_key or None)
            if settings.langsmith_tracing:
                from langsmith.wrappers import wrap_anthropic

                settings.export_tracing_env()  # T59: LangSmith reads only os.environ
                client = wrap_anthropic(client)
        self._client = client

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
        response = self._client.messages.create(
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
        response = self._client.messages.parse(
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


@lru_cache
def get_llm() -> LLM:
    """The LLM every use case gets: the provider client wrapped in IBAN redaction (T72)."""
    from onboarding.infrastructure.llm.redacting import RedactingLLM

    settings = get_settings()
    if settings.llm_provider == "anthropic":
        return RedactingLLM(AnthropicLLM(settings))
    raise ValueError(f"unknown LLM provider: {settings.llm_provider}")
