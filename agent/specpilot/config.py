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

    # --- Browser ---
    headless: bool = True
    viewport_width: int = 1280
    viewport_height: int = 800
    browser_executable_path: str | None = None  # use a system Chrome/Chromium instead
    browser_args: str = ""  # comma-separated extra Chromium flags, e.g. "--no-sandbox"
    action_timeout_ms: int = 8000
    navigation_timeout_ms: int = 20000
    allowed_hosts: str = ""  # comma-separated extra hostnames the agent may navigate to
    max_elements: int = 120  # interactive elements shown to the model per page

    # --- Agent ---
    max_steps_per_criterion: int = 25
    criterion_timeout_s: int = 240
    use_vision: bool = True  # send a screenshot with every decision
    data_dir: str = "data"  # where runs, screenshots and reports are written

    @property
    def browser_arg_list(self) -> list[str]:
        return [a.strip() for a in self.browser_args.split(",") if a.strip()]

    @property
    def allowed_host_list(self) -> list[str]:
        return [h.strip().lower() for h in self.allowed_hosts.split(",") if h.strip()]

    # --- Audit run ---
    max_scenarios_per_criterion: int = 3  # normal + negative/edge scenarios per criterion
    replay_failures: bool = True  # re-run each failed scenario in a fresh browser to confirm it
    max_cost_usd: float | None = None  # stop starting new criteria once spend reaches this
    pricing_file: str | None = None  # JSON overriding the built-in price table (USD per MTok)
    verifier_images: int = 2  # screenshots shown to the verifier (0 disables)

    # --- Web API and dashboard ---
    web_host: str = "127.0.0.1"  # the API has no authentication: keep it on loopback
    web_port: int = 8000
    web_dist_dir: str | None = None  # built dashboard; defaults to agent/web/dist when present
    web_max_concurrent_runs: int = 1  # further runs wait in the queue
    web_max_prd_chars: int = 200_000
    web_cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"  # Vite dev server

    @property
    def web_cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.web_cors_origins.split(",") if o.strip()]

    # --- Resilience ---
    llm_max_retries: int = 4  # transient API errors (rate limit, overload) are retried with backoff
    llm_timeout_s: float = 120.0  # per request

    # --- Test-data isolation ---
    reset_command: str | None = None  # run before every scenario to restore the app's seed data
    reset_timeout_s: int = 60


@lru_cache
def get_settings() -> Settings:
    return Settings()
