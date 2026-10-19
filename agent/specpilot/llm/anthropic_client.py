"""Anthropic implementation of :class:`LLMClient` using forced tool use for structured output."""

from __future__ import annotations

import base64
from collections.abc import Sequence
from typing import Any

from pydantic import ValidationError

from specpilot.llm.base import LLMError, T
from specpilot.llm.usage import Usage, UsageTracker

TOOL_NAME = "respond"


def _media_type(image: bytes) -> str:
    if image.startswith(b"\x89PNG"):
        return "image/png"
    if image.startswith(b"\xff\xd8"):
        return "image/jpeg"
    if image[:4] == b"RIFF" and image[8:12] == b"WEBP":
        return "image/webp"
    return "image/png"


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
        system_block: dict[str, Any] = {"type": "text", "text": system}
        if self.prompt_caching:
            # The (long, identical) system prompt is re-sent on every call of a stage.
            system_block["cache_control"] = {"type": "ephemeral"}
        used_model = model or self.model
        try:
            response = self._client.messages.create(
                model=used_model,
                max_tokens=max_tokens or self.max_tokens,
                system=[system_block],
                messages=[{"role": "user", "content": content}],
                tools=[tool],
                tool_choice={"type": "tool", "name": TOOL_NAME},
            )
        except Exception as exc:  # the SDK raises several distinct error types
            raise LLMError(f"Anthropic request failed: {exc}") from exc

        self.usage.record(stage, used_model, _usage_from(response))
        for block in response.content:
            if getattr(block, "type", None) == "tool_use":
                try:
                    return schema.model_validate(block.input)
                except ValidationError as exc:
                    raise LLMError(f"Model output did not match {schema.__name__}: {exc}") from exc
        raise LLMError("Model returned no structured output")
