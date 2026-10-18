"""Turn PRD text (or an already parsed spec in JSON) into a :class:`ParsedSpec`."""

from __future__ import annotations

from specpilot.config import Settings
from specpilot.llm import LLMClient
from specpilot.schemas import ParsedSpec
from specpilot.spec.parser import SpecParser


def load_spec_text(
    text: str, client: LLMClient, settings: Settings, *, json_ok: bool
) -> ParsedSpec:
    """Parse ``text``; a valid ``ParsedSpec`` JSON document is accepted as-is when ``json_ok``."""
    if json_ok:
        try:
            return ParsedSpec.model_validate_json(text)
        except ValueError:
            pass  # not a parsed spec; treat it as a PRD written as text
    return SpecParser(client, model=settings.model_for("spec")).parse(text)
