"""Provider-agnostic LLM interface used by every SpecPilot stage."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel

from specpilot.llm.usage import UsageTracker

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    """The model call failed or returned output that could not be used."""


@runtime_checkable
class LLMClient(Protocol):
    """Anything that can answer a prompt with a validated Pydantic object.

    Every stage asks for *structured* output (a ``schema``), which keeps the pipeline
    typed end to end and makes the model trivial to replace with a mock in tests.

    ``stage`` labels the call for cost accounting ("spec", "plan", "agent", "verify");
    ``model`` overrides the client's default model for this call.
    """

    name: str
    usage: UsageTracker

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
    ) -> T: ...
