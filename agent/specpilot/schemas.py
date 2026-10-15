"""Typed contracts shared by every SpecPilot stage."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------------------
# Specification (the PRD is the source of truth)
# ---------------------------------------------------------------------------


class Priority(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"

    @property
    def weight(self) -> int:
        """Weight used when computing the overall compliance score."""
        return {"high": 3, "medium": 2, "low": 1}[self.value]


class Criterion(BaseModel):
    """One testable behaviour taken from the specification."""

    id: str  # e.g. "R3.C2"
    requirement_id: str  # e.g. "R3"
    statement: str
    expected_outcome: str
    source_excerpt: str = ""  # the PRD wording this came from, verbatim
    excerpt_verified: bool = True  # False if the excerpt was not found in the PRD text
    preconditions: list[str] = Field(default_factory=list)
    priority: Priority = Priority.MEDIUM
    # "limited": hard to observe through the UI alone (for example "never calls an external
    # bank"). The agent still checks what it can, and must say what it could not verify.
    verifiability: Literal["direct", "limited"] = "direct"
    verifiability_note: str = ""


class Requirement(BaseModel):
    id: str  # e.g. "R3"
    title: str
    description: str = ""
    priority: Priority = Priority.MEDIUM
    criteria: list[Criterion] = Field(default_factory=list)


class ParsedSpec(BaseModel):
    title: str = "Untitled specification"
    summary: str = ""
    source_format: Literal["markdown", "user_story", "gherkin", "free_text"] = "free_text"
    requirements: list[Requirement] = Field(default_factory=list)
    out_of_scope: list[str] = Field(default_factory=list)  # PRD items that must not be tested
    parsed_at: datetime = Field(default_factory=utcnow)

    def all_criteria(self) -> list[Criterion]:
        return [c for r in self.requirements for c in r.criteria]
