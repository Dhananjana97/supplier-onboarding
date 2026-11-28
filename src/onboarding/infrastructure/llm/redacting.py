"""RedactingLLM: wraps any LLM so no IBAN in text ever reaches the model or LangSmith (T72).

redact every text part (system prompt, message strings, text blocks) → fail-closed check →
call the wrapped LLM → put the real IBANs back into the answer. Image blocks pass through
unchanged (known gap: R49b, TQ12).
"""

from typing import Any

from pydantic import BaseModel

from onboarding.domain.redaction import contains_iban, redact, restore
from onboarding.infrastructure.config import LLMRole
from onboarding.infrastructure.llm.client import LLM, LLMError, Message


class RedactionBlocked(LLMError):
    """An IBAN-shaped string survived redaction; the call is not sent."""


def _redact_content(content: Any, mapping: dict[str, str]) -> Any:
    if isinstance(content, str):
        return redact(content, mapping)
    if isinstance(content, list):
        out = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                block = {**block, "text": redact(block["text"], mapping)}
            out.append(block)
        return out
    return content


def _texts(system: str, messages: list[Message]) -> list[str]:
    texts = [system]
    for m in messages:
        content = m.get("content")
        if isinstance(content, str):
            texts.append(content)
        elif isinstance(content, list):
            texts += [b["text"] for b in content if isinstance(b, dict) and b.get("type") == "text"]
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
