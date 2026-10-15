"""Runtime configuration, driven by environment variables (see ``.env.example``)."""

from __future__ import annotations

from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SPECPILOT_", env_file=".env", extra="ignore")

    # --- LLM ---
    anthropic_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("ANTHROPIC_API_KEY", "SPECPILOT_ANTHROPIC_API_KEY"),
    )
    llm_provider: str = "anthropic"  # "anthropic" or "mock"
    llm_model: str = "claude-sonnet-5-5"  # default model for every stage
    # Optional per-stage overrides: e.g. a cheaper model for the many browser-driving calls and
    # a stronger one for planning and verification. Unset stages use ``llm_model``.
    llm_model_planner: str | None = None
    llm_model_agent: str | None = None
    llm_model_verifier: str | None = None
    llm_max_tokens: int = 4096
    llm_prompt_caching: bool = True

    def model_for(self, stage: str) -> str:
        """Model used for a pipeline stage ('spec', 'plan', 'agent' or 'verify')."""
        override = {
            "plan": self.llm_model_planner,
            "agent": self.llm_model_agent,
            "verify": self.llm_model_verifier,
        }.get(stage)
        return override or self.llm_model


@lru_cache
def get_settings() -> Settings:
    return Settings()
