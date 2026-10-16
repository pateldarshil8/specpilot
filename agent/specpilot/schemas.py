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


# ---------------------------------------------------------------------------
# Browser observation and agent actions
# ---------------------------------------------------------------------------


class ElementInfo(BaseModel):
    """One interactive element, addressed by a short ref such as ``e7``."""

    ref: str
    tag: str
    role: str
    name: str = ""
    type: str = ""
    value: str = ""
    checked: bool | None = None
    disabled: bool = False
    href: str = ""
    options: list[str] = Field(default_factory=list)

    def describe(self) -> str:
        parts = [f"[{self.ref}]", self.role or self.tag]
        if self.name:
            parts.append(f'"{self.name}"')
        if self.type and self.type not in {"text", "submit", "button"}:
            parts.append(f"type={self.type}")
        if self.value and self.role not in {"button", "link"}:
            parts.append(f"value={self.value!r}")
        if self.options:
            parts.append("options=" + "|".join(self.options))
        if self.checked is not None:
            parts.append("checked" if self.checked else "unchecked")
        if self.disabled:
            parts.append("disabled")
        if self.href:
            parts.append(f"-> {self.href}")
        return " ".join(parts)


class Observation(BaseModel):
    """What the agent (and the verifier) can see of the page at one moment."""

    url: str
    title: str = ""
    visible_text: str = ""
    headings: list[str] = Field(default_factory=list)
    elements: list[ElementInfo] = Field(default_factory=list)
    total_elements: int = 0
    screenshot_path: str | None = None  # relative to the run's evidence root
    console_errors: list[str] = Field(default_factory=list)  # new since the last observation
    failed_requests: list[str] = Field(default_factory=list)
    dialogs: list[str] = Field(default_factory=list)

    def to_prompt(self, max_text_chars: int = 2500, max_elements: int = 80) -> str:
        lines = [f"URL: {self.url}", f"Title: {self.title}"]
        if self.headings:
            lines.append("Headings: " + " | ".join(self.headings[:10]))
        for label, items in (
            ("New console errors", self.console_errors),
            ("New failed requests", self.failed_requests),
            ("Dialogs shown (auto-accepted)", self.dialogs),
        ):
            if items:
                lines.append(f"{label}: " + " ; ".join(items[:5]))
        text = self.visible_text
        if len(text) > max_text_chars:
            extra = len(self.visible_text) - max_text_chars
            text = text[:max_text_chars] + f"\n...[{extra} more chars]"
        lines.append("Visible text:\n" + (text or "(none)"))
        shown = self.elements[:max_elements]
        lines.append("Interactive elements:")
        lines.extend(e.describe() for e in shown) if shown else lines.append("(none)")
        hidden = max(self.total_elements, len(self.elements)) - len(shown)
        if hidden > 0:
            lines.append(f"...and {hidden} more (scroll or navigate to reach them)")
        return "\n".join(lines)


class ActionKind(StrEnum):
    NAVIGATE = "navigate"
    CLICK = "click"
    TYPE = "type"
    SELECT = "select"
    PRESS = "press"
    SCROLL = "scroll"
    WAIT = "wait"
    ASSERT_TEXT = "assert_text"
    BACK = "back"
    DONE = "done"


class Action(BaseModel):
    kind: ActionKind
    ref: str | None = Field(default=None, description="Element ref like 'e7' (click/type/select).")
    value: str | None = Field(
        default=None,
        description=(
            "navigate: URL or path. type: text to enter. select: option label. press: key name "
            "such as Enter. scroll: 'up' or 'down'. assert_text: text to look for."
        ),
    )
    submit: bool = Field(default=False, description="type only: press Enter after typing.")
    ms: int | None = Field(default=None, description="wait only: milliseconds (max 5000).")
    expect_present: bool = Field(
        default=True, description="assert_text only: false asserts the text is NOT on the page."
    )
    completed: bool | None = Field(
        default=None,
        description="done only: true if you carried out the goal, false if you were blocked.",
    )
    summary: str | None = Field(
        default=None,
        description="done only: factual summary of what you did and observed (exact text/numbers).",
    )

    def short(self) -> str:
        bits = [self.kind.value]
        if self.ref:
            bits.append(f"[{self.ref}]")
        if self.value is not None:
            bits.append(repr(self.value))
        if self.kind is ActionKind.ASSERT_TEXT and not self.expect_present:
            bits.append("(absent)")
        return " ".join(bits)


class AgentDecision(BaseModel):
    thought: str = Field(description="One or two sentences: what you see and why this action.")
    action: Action


class ActionResult(BaseModel):
    ok: bool  # did the action execute?
    message: str
    assertion: bool | None = None  # for assert_text: did the assertion hold?


class StepRecord(BaseModel):
    index: int
    thought: str = ""
    action: Action
    result: ActionResult
    url: str = ""
    title: str = ""
    screenshot: str | None = None
    text_excerpt: str = ""
    new_console_errors: list[str] = Field(default_factory=list)
    new_failed_requests: list[str] = Field(default_factory=list)
    dialogs: list[str] = Field(default_factory=list)


class FinishReason(StrEnum):
    DONE = "done"
    MAX_STEPS = "max_steps"
    TIMEOUT = "timeout"
    LOOP = "loop"
    ERROR = "error"


class ExecutionTask(BaseModel):
    """Everything the browser agent needs to work on one criterion."""

    criterion_id: str
    statement: str
    expected_outcome: str
    goal: str
    preconditions: list[str] = Field(default_factory=list)
    strategy_notes: str = ""
    max_steps: int = 25


class ExecutionResult(BaseModel):
    criterion_id: str
    goal: str
    steps: list[StepRecord] = Field(default_factory=list)
    finished_reason: FinishReason
    completed: bool | None = None  # the agent's own view: did it get to do the test?
    summary: str = ""  # the agent's factual account of what it observed
    error: str | None = None
    final_url: str = ""
    final_title: str = ""
    final_text: str = ""
    final_screenshot: str | None = None
    console_errors: list[str] = Field(default_factory=list)
    failed_requests: list[str] = Field(default_factory=list)
    dialogs: list[str] = Field(default_factory=list)
    blocked_navigations: list[str] = Field(default_factory=list)
    duration_s: float = 0.0
    started_at: datetime = Field(default_factory=utcnow)
