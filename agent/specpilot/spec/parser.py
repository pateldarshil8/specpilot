"""Spec parser: a written PRD -> structured, testable, traceable requirements."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from specpilot.llm.base import LLMClient
from specpilot.schemas import Criterion, ParsedSpec, Priority, Requirement
from specpilot.spec.prompts import SPEC_SYSTEM, SPEC_USER

MAX_SPEC_CHARS = 60_000
MAX_CRITERIA = 80
MAX_EXCERPT_CHARS = 400


class SpecParseError(ValueError):
    """The specification could not be turned into testable criteria."""


# --- What we ask the model for (IDs are assigned by code, never by the model) ---


class RawCriterion(BaseModel):
    statement: str
    expected_outcome: str
    source_excerpt: str = ""
    preconditions: list[str] = Field(default_factory=list)
    priority: Priority | None = None  # inherits the requirement's priority when omitted
    verifiability: Literal["direct", "limited"] = "direct"
    verifiability_note: str = ""


class RawRequirement(BaseModel):
    title: str
    description: str = ""
    priority: Priority = Priority.MEDIUM
    criteria: list[RawCriterion] = Field(default_factory=list)


class RawSpec(BaseModel):
    title: str = ""
    summary: str = ""
    requirements: list[RawRequirement] = Field(default_factory=list)
    out_of_scope: list[str] = Field(default_factory=list)


def detect_format(text: str) -> Literal["markdown", "user_story", "gherkin", "free_text"]:
    """Cheap, deterministic guess at how the spec is written (informational only)."""
    if re.search(r"^\s*(feature|scenario)\b", text, re.I | re.M) and re.search(
        r"^\s*(given|when|then)\b", text, re.I | re.M
    ):
        return "gherkin"
    if re.search(r"\bas an?\b.{1,80}?,?\s+i\s+(want|need|can|should)\b", text, re.I | re.S):
        return "user_story"
    if re.search(r"^\s{0,3}(#{1,6}\s|[-*+]\s|\d+[.)]\s)", text, re.M):
        return "markdown"
    return "free_text"


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def _loose(text: str) -> str:
    """Alphanumerics only, so markdown emphasis or quote styles don't break excerpt matching."""
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


class SpecParser:
    def __init__(self, llm: LLMClient, model: str | None = None) -> None:
        self.llm = llm
        self.model = model

    def parse(self, text: str) -> ParsedSpec:
        text = text.strip()
        if not text:
            raise SpecParseError("The specification is empty.")
        if len(text) > MAX_SPEC_CHARS:
            raise SpecParseError(
                f"The specification is too long ({len(text):,} characters; "
                f"the limit is {MAX_SPEC_CHARS:,}). Split it into smaller parts."
            )

        raw = self.llm.complete_json(
            system=SPEC_SYSTEM,
            user=SPEC_USER.format(spec=text),
            schema=RawSpec,
            stage="spec",
            model=self.model,
        )
        return self._normalise(raw, text)

    def _normalise(self, raw: RawSpec, text: str) -> ParsedSpec:
        source = _loose(text)
        seen: set[str] = set()
        requirements: list[Requirement] = []
        total = 0
        truncated = False

        for raw_req in raw.requirements:
            title = raw_req.title.strip()
            if not title and not raw_req.criteria:
                continue
            req = Requirement(
                id=f"R{len(requirements) + 1}",
                title=title or f"Requirement {len(requirements) + 1}",
                description=raw_req.description.strip(),
                priority=raw_req.priority,
            )
            # A requirement with no explicit criteria still has to be tested.
            raw_criteria = list(raw_req.criteria) or [_synthesise(req.title, req.description)]
            for raw_crit in raw_criteria:
                statement = raw_crit.statement.strip()
                expected = raw_crit.expected_outcome.strip()
                if not statement or not expected:
                    continue
                key = _norm(statement)
                if key in seen:
                    continue
                if total >= MAX_CRITERIA:
                    truncated = True
                    break
                seen.add(key)
                total += 1
                excerpt = raw_crit.source_excerpt.strip()[:MAX_EXCERPT_CHARS]
                req.criteria.append(
                    Criterion(
                        id=f"{req.id}.C{len(req.criteria) + 1}",
                        requirement_id=req.id,
                        statement=statement,
                        expected_outcome=expected,
                        source_excerpt=excerpt,
                        # Grounding check: an excerpt the PRD doesn't contain is a hallucination.
                        excerpt_verified=bool(excerpt) and _loose(excerpt) in source,
                        preconditions=[p.strip() for p in raw_crit.preconditions if p.strip()],
                        priority=raw_crit.priority or req.priority,
                        verifiability=raw_crit.verifiability,
                        verifiability_note=raw_crit.verifiability_note.strip(),
                    )
                )
            if req.criteria:
                requirements.append(req)

        if not requirements:
            raise SpecParseError(
                "No testable criteria could be extracted. Add concrete, observable behaviour "
                "to the specification (what a user does and what they should see)."
            )

        summary = raw.summary.strip()
        if truncated:
            summary = (summary + f" (Only the first {MAX_CRITERIA} criteria were kept.)").strip()
        return ParsedSpec(
            title=raw.title.strip() or "Untitled specification",
            summary=summary,
            source_format=detect_format(text),
            requirements=requirements,
            out_of_scope=[s.strip() for s in raw.out_of_scope if s.strip()],
        )


def _synthesise(title: str, description: str) -> RawCriterion:
    return RawCriterion(
        statement=title,
        expected_outcome=description or f"The behaviour described by '{title}' works as specified.",
    )
