"""Anthropic implementation of :class:`LLMClient` using forced tool use for structured output."""

from __future__ import annotations

import base64
from collections.abc import Sequence
from typing import Any

from pydantic import ValidationError

from specpilot.llm.base import LLMError, T
from specpilot.llm.usage import Usage, UsageTracker

TOOL_NAME = "respond"
AUTO_HINT = (
    f"\n\nAnswer only by calling the `{TOOL_NAME}` tool exactly once. Do not reply with plain text."
)


def _media_type(image: bytes) -> str:
    if image.startswith(b"\x89PNG"):
        return "image/png"
    if image.startswith(b"\xff\xd8"):
        return "image/jpeg"
    if image[:4] == b"RIFF" and image[8:12] == b"WEBP":
        return "image/webp"
    return "image/png"


# Structured answers for these stages can be long (one criterion or scenario per behaviour), and a
# truncated tool call is unusable, so they never run below this budget whatever the config says.
STAGE_MIN_TOKENS = {"spec": 16000, "plan": 16000}


def _forced_choice_rejected(exc: Exception) -> bool:
    """True when the API refused a forced ``tool_choice`` for this model."""
    return "tool_choice" in str(exc).lower()


def _usage_from(response: Any) -> Usage:
    raw = getattr(response, "usage", None)

    def num(name: str) -> int:
        return int(getattr(raw, name, 0) or 0)

    return Usage(
        input_tokens=num("input_tokens"),
        output_tokens=num("output_tokens"),
        cache_read_tokens=num("cache_read_input_tokens"),
        cache_write_tokens=num("cache_creation_input_tokens"),
        calls=1,
    )


def _raise_if_truncated(response: Any, budget: int) -> None:
    if getattr(response, "stop_reason", None) == "max_tokens":
        raise LLMError(
            f"The model's answer was cut off at {budget} tokens. "
            "Raise SPECPILOT_LLM_MAX_TOKENS or shorten the input."
        )


def _tool_input(response: Any) -> Any:
    for block in response.content:
        if getattr(block, "type", None) == "tool_use":
            return block.input
    return None


class AnthropicClient:
    def __init__(
        self,
        api_key: str | None,
        model: str,
        max_tokens: int = 4096,
        prompt_caching: bool = True,
        client: Any | None = None,
        max_retries: int = 2,
        timeout_s: float = 120.0,
    ) -> None:
        if client is None:
            import anthropic

            # The SDK retries rate limits, overloads and dropped connections with backoff.
            client = anthropic.Anthropic(
                api_key=api_key, max_retries=max_retries, timeout=timeout_s
            )
        self._client: Any = client
        self.model = model
        self.max_tokens = max_tokens
        self.prompt_caching = prompt_caching
        self.name = f"anthropic:{model}"
        self.usage = UsageTracker()
        # Some models reject a forced tool_choice; once seen, fall back to "auto" for the run.
        self._force_tool = True

    def _create(self, **kwargs: Any) -> Any:
        try:
            return self._client.messages.create(**kwargs)
        except Exception as exc:  # the SDK raises several distinct error types
            raise LLMError(f"Anthropic request failed: {exc}") from exc

    def complete_json(
        self,
        *,
        system: str,
        user: str,
        schema: type[T],
        images: Sequence[bytes] | None = None,
        max_tokens: int | None = None,
        stage: str = "",
        model: str | None = None,
    ) -> T:
        content: list[dict[str, Any]] = []
        for image in images or []:
            content.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": _media_type(image),
                        "data": base64.b64encode(image).decode(),
                    },
                }
            )
        content.append({"type": "text", "text": user})
        tool = {
            "name": TOOL_NAME,
            "description": "Return your answer in exactly this structure.",
            "input_schema": schema.model_json_schema(),
        }
        used_model = model or self.model
        budget = max(max_tokens or self.max_tokens, STAGE_MIN_TOKENS.get(stage, 0))

        def request(force: bool) -> Any:
            text = system if force else system + AUTO_HINT
            block: dict[str, Any] = {"type": "text", "text": text}
            if self.prompt_caching:
                # The (long, identical) system prompt is re-sent on every call of a stage.
                block["cache_control"] = {"type": "ephemeral"}
            choice: dict[str, Any] = (
                {"type": "tool", "name": TOOL_NAME} if force else {"type": "auto"}
            )
            return self._create(
                model=used_model,
                max_tokens=budget,
                system=[block],
                messages=[{"role": "user", "content": content}],
                tools=[tool],
                tool_choice=choice,
            )

        if self._force_tool:
            try:
                response = request(True)
            except LLMError as exc:
                if not _forced_choice_rejected(exc):
                    raise
                self._force_tool = False
                response = request(False)
        else:
            response = request(False)

        self.usage.record(stage, used_model, _usage_from(response))
        _raise_if_truncated(response, budget)
        block_out = _tool_input(response)
        if block_out is None and not self._force_tool:
            # Without a forced choice the model may answer in prose; ask once more.
            response = request(False)
            self.usage.record(stage, used_model, _usage_from(response))
            block_out = _tool_input(response)
        if block_out is not None:
            try:
                return schema.model_validate(block_out)
            except ValidationError as first:
                # A malformed structure is usually a one-off slip; ask once more before failing.
                response = request(self._force_tool)
                self.usage.record(stage, used_model, _usage_from(response))
                retry_out = _tool_input(response)
                try:
                    if retry_out is None:
                        raise first
                    return schema.model_validate(retry_out)
                except ValidationError as exc:
                    raise LLMError(f"Model output did not match {schema.__name__}: {exc}") from exc
        raise LLMError("Model returned no structured output")
