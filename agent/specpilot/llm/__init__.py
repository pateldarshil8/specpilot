"""LLM abstraction layer."""

from __future__ import annotations

from specpilot.config import Settings
from specpilot.llm.base import LLMClient, LLMError
from specpilot.llm.mock import MockLLM
from specpilot.llm.usage import Usage, UsageTracker

__all__ = ["LLMClient", "LLMError", "MockLLM", "Usage", "UsageTracker", "create_llm"]


def create_llm(settings: Settings) -> LLMClient:
    """Build the LLM client selected by ``settings.llm_provider``."""
    provider = settings.llm_provider.lower()
    if provider == "mock":
        return MockLLM()
    if provider == "anthropic":
        if not settings.anthropic_api_key:
            raise LLMError("ANTHROPIC_API_KEY is not set. Add it to your environment or .env file.")
        from specpilot.llm.anthropic_client import AnthropicClient

        return AnthropicClient(
            api_key=settings.anthropic_api_key,
            model=settings.llm_model,
            max_tokens=settings.llm_max_tokens,
            prompt_caching=settings.llm_prompt_caching,
            max_retries=settings.llm_max_retries,
            timeout_s=settings.llm_timeout_s,
        )
    raise LLMError(f"Unknown LLM provider: {settings.llm_provider!r}")
