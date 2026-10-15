"""Deterministic LLM for tests, CI and offline demos."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from specpilot.llm.base import LLMError, T
from specpilot.llm.usage import Usage, UsageTracker

Handler = Callable[[str, str, Sequence[bytes], type[BaseModel]], BaseModel | dict[str, Any]]


@dataclass
class Call:
    schema: str
    system: str
    user: str
    images: int
    stage: str = ""
    model: str | None = None


@dataclass
class MockLLM:
    """Answers by schema name.

    ``responses`` maps a schema class name (e.g. ``"RawSpec"``) to either

    * a list of ready-made answers (model instances, dicts or callables), consumed in order, or
    * a callable ``(system, user, images, schema) -> answer`` for dynamic behaviour.

    Each call is recorded in ``calls`` and, so that cost reporting can be tested, accounted
    in ``usage`` using ``tokens_per_call`` (input, output).
    """

    responses: Mapping[str, list[Any] | Handler] = field(default_factory=dict)
    name: str = "mock"
    tokens_per_call: tuple[int, int] = (1000, 100)
    calls: list[Call] = field(default_factory=list)
    usage: UsageTracker = field(default_factory=UsageTracker)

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
        self.calls.append(Call(schema.__name__, system, user, len(images or []), stage, model))
        handler = self.responses.get(schema.__name__)
        if handler is None:
            raise LLMError(f"MockLLM has no response configured for {schema.__name__}")
        if callable(handler):
            answer = handler(system, user, list(images or []), schema)
        else:
            if not handler:
                raise LLMError(f"MockLLM ran out of queued responses for {schema.__name__}")
            answer = handler.pop(0)
            if callable(answer):
                answer = answer(system, user, list(images or []), schema)
        tokens_in, tokens_out = self.tokens_per_call
        self.usage.record(stage, model or "mock", Usage(tokens_in, tokens_out, calls=1))
        if isinstance(answer, schema):
            return answer
        if isinstance(answer, BaseModel):
            return schema.model_validate(answer.model_dump())
        return schema.model_validate(answer)
