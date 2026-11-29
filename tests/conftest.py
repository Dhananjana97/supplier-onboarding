"""Fixtures shared by unit and integration tests."""

import os

# Tests don't send traces to LangSmith unless a test turns tracing on itself (the .env may enable it)
os.environ["LANGSMITH_TRACING"] = "false"

import pytest

from tests.fakes import FakeEmbedder, FakeLLM


@pytest.fixture
def fake_llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture
def fake_embedder() -> FakeEmbedder:
    return FakeEmbedder()


def pytest_addoption(parser):
    parser.addoption(
        "--record",
        action="store_true",
        default=False,
        help="re-record LLM / embedding responses for the replay tests (needs API keys)",
    )
    parser.addoption(
        "--record-missing",
        action="store_true",
        default=False,
        help="record only the LLM / embedding calls that have no recording yet; replay the rest "
        "(needs API keys and the pinned models in .env)",
    )
