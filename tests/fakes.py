"""Fakes shared by all tests: no network, deterministic results.

FakeLLM answers from a queue of canned replies per role and records every call, so a test can
check which model role was used and what was sent. FakeEmbedder turns text into a stable vector,
so the same text always gets the same embedding.
"""

import hashlib
import math
from collections import defaultdict, deque
from typing import Any

from onboarding.infrastructure.llm.client import LLMError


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


class FakeEmbedder:
    def __init__(self, dimensions: int = 1536) -> None:
        self.dimensions = dimensions
        self.calls: list[tuple[str, int]] = []

    def _vector(self, text: str) -> list[float]:
        seed = hashlib.sha256(text.encode()).digest()
        raw = [((seed[i % len(seed)] + i) % 251) / 250 - 0.5 for i in range(self.dimensions)]
        norm = math.sqrt(sum(x * x for x in raw)) or 1.0
        return [x / norm for x in raw]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(("document", len(texts)))
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        self.calls.append(("query", 1))
        return self._vector(text)
