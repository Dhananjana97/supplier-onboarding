"""Fakes shared by all tests: no network, no database, deterministic results.

- `FakeLLM`, `FakeEmbedder`: canned model answers and stable vectors.
- `InMemoryUnitOfWork` with in-memory repositories (D-R6): the real contracts over dicts.
- `FakeDispatcher`, `MemoryStorage`, `FakeMailbox`.
"""

from tests.fakes.dispatcher import FakeDispatcher
from tests.fakes.embedder import FakeEmbedder
from tests.fakes.llm import FakeLLM, onboarding_llm
from tests.fakes.storage import MemoryStorage
from tests.fakes.unit_of_work import InMemoryUnitOfWork

__all__ = [
    "FakeDispatcher",
    "FakeEmbedder",
    "FakeLLM",
    "InMemoryUnitOfWork",
    "MemoryStorage",
    "onboarding_llm",
]
