"""RedactingLLM: wraps any LLM so no IBAN in text ever reaches the model or LangSmith (T72).

redact every text part (system prompt, message strings, text blocks) → fail-closed check →
call the wrapped LLM → put the real IBANs back into the answer. Image blocks pass through
unchanged (known gap: R49b, TQ12).
"""

from collections.abc import Iterator
from typing import Any

from pydantic import BaseModel

from onboarding.domain.exceptions import LLMError
from onboarding.domain.interfaces.llm import LLM, LLMRole, Message, ToolTurn
from onboarding.domain.redaction import contains_iban, redact, restore
from onboarding.domain.rules.review.stream_restore import StreamRestorer


class RedactionBlocked(LLMError):
    """An IBAN-shaped string survived redaction; the call is not sent."""


def _redact_value(value: Any, mapping: dict[str, str]) -> Any:
    if isinstance(value, str):
        return redact(value, mapping)
    if isinstance(value, dict):
        return {k: _redact_value(v, mapping) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_value(v, mapping) for v in value]
    return value


def _redact_content(content: Any, mapping: dict[str, str]) -> Any:
    """Text, tool-use inputs and tool results are redacted; images pass through."""
    if isinstance(content, str):
        return redact(content, mapping)
    if isinstance(content, list):
        out = []
        for block in content:
            if isinstance(block, dict):
                kind = block.get("type")
                if kind == "text":
                    block = {**block, "text": redact(block["text"], mapping)}
                elif kind == "tool_use":
                    block = {**block, "input": _redact_value(block.get("input"), mapping)}
                elif kind == "tool_result":
                    block = {**block, "content": _redact_content(block.get("content"), mapping)}
            out.append(block)
        return out
    return content


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for k, v in value.items() if k not in ("source",) for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


def _texts(system: str, messages: list[Message]) -> list[str]:
    """Every string that would reach the model (image data excluded)."""
    texts = [system]
    for m in messages:
        texts += _strings(m.get("content"))
    return texts


class RedactingLLM:
    def __init__(self, inner: LLM):
        self._inner = inner

    def _prepare(self, system: str, messages: list[Message]) -> tuple[str, list, dict[str, str]]:
        mapping: dict[str, str] = {}
        system = redact(system, mapping)
        messages = [{**m, "content": _redact_content(m.get("content"), mapping)} for m in messages]
        if any(contains_iban(t) for t in _texts(system, messages)):
            raise RedactionBlocked("blocked: an IBAN is still present after redaction")
        return system, messages, mapping

    def text(
        self, role: LLMRole, messages: list[Message], *, system: str = "", max_tokens: int = 4096
    ) -> str:
        system, messages, mapping = self._prepare(system, messages)
        return restore(
            self._inner.text(role, messages, system=system, max_tokens=max_tokens), mapping
        )

    def structured[T: BaseModel](
        self,
        role: LLMRole,
        messages: list[Message],
        schema: type[T],
        *,
        system: str = "",
        max_tokens: int = 16000,
    ) -> T:
        system, messages, mapping = self._prepare(system, messages)
        result = self._inner.structured(
            role, messages, schema, system=system, max_tokens=max_tokens
        )
        if not mapping:
            return result
        return schema.model_validate(restore(result.model_dump(), mapping))

    def tools(
        self,
        role: LLMRole,
        messages: list[Message],
        tools: list[dict[str, Any]],
        *,
        system: str = "",
        max_tokens: int = 4096,
    ) -> ToolTurn:
        system, messages, mapping = self._prepare(system, messages)
        turn = self._inner.tools(role, messages, tools, system=system, max_tokens=max_tokens)
        return ToolTurn(turn.stop_reason, restore(turn.content, mapping))

    def stream(
        self,
        role: LLMRole,
        messages: list[Message],
        *,
        system: str = "",
        max_tokens: int = 4096,
        tools: list[dict[str, Any]] | None = None,
    ) -> Iterator[str]:
        """Streams with placeholders restored once complete (D-P7g)."""
        system, messages, mapping = self._prepare(system, messages)
        restorer = StreamRestorer(mapping)
        for chunk in self._inner.stream(
            role, messages, system=system, max_tokens=max_tokens, tools=tools
        ):
            if text := restorer.feed(chunk):
                yield text
        if tail := restorer.flush():
            yield tail
