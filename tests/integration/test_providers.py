"""Live provider tests: one real call each. Skipped when the API key is not set.

These cost a fraction of a cent per run.
"""

import pytest
from pydantic import BaseModel

from onboarding.infrastructure.config import Settings
from onboarding.infrastructure.llm.client import AnthropicLLM
from onboarding.infrastructure.llm.embeddings import VoyageEmbedder

pytestmark = pytest.mark.integration

settings = Settings()


class Capital(BaseModel):
    country: str
    capital: str


@pytest.mark.skipif(not settings.anthropic_api_key, reason="ANTHROPIC_API_KEY not set")
def test_anthropic_structured_call():
    llm = AnthropicLLM(settings)
    out = llm.structured(
        "classify",
        [{"role": "user", "content": "The capital of the Netherlands?"}],
        Capital,
        max_tokens=2000,
    )
    assert out.capital.lower() == "amsterdam"


@pytest.mark.skipif(not settings.voyage_api_key, reason="VOYAGE_API_KEY not set")
def test_voyage_embedding_has_configured_dimensions():
    import voyageai.error

    try:
        vector = VoyageEmbedder(settings).embed_query("supplier liability insurance minimum")
    except voyageai.error.RateLimitError:
        pytest.skip(
            "Voyage rate limit (account without payment method: 3 requests / 10K tokens a minute)"
        )
    assert len(vector) == settings.embedding_dimensions
