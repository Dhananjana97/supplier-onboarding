"""Fixtures shared by unit and integration tests."""

import pytest

from tests.fakes import FakeEmbedder, FakeLLM


@pytest.fixture
def fake_llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture
def fake_embedder() -> FakeEmbedder:
    return FakeEmbedder()
