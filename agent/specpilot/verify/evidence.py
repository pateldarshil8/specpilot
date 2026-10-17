"""Turn execution results into (a) a prompt for the verifier and (b) a text corpus used to
check that the verifier's quoted evidence really appears in what was recorded."""

from __future__ import annotations

import re

from specpilot.report.repro import repro_steps
from specpilot.schemas import ActionKind, ExecutionResult, Scenario

MAX_FINAL_TEXT = 1800
MAX_STEP_TEXT = 500


def norm(text: str) -> str:
    """Case, whitespace and quote-style insensitive form used for matching."""
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"')
    text = text.replace("”", '"').replace(" ", " ")
    return re.sub(r"\s+", " ", text).strip().lower()


def corpus(results: list[ExecutionResult]) -> str:
    """Everything observed, normalized: page text, action results, summaries, errors."""
    parts: list[str] = []
    for r in results:
        parts += [r.final_text, r.summary, r.final_title, r.final_url]
        parts += r.console_errors + r.failed_requests + r.dialogs
        for s in r.steps:
            parts += [s.text_excerpt, s.result.message, s.title, s.url]
            parts += s.new_console_errors + s.new_failed_requests + s.dialogs
    return norm(" \n ".join(p for p in parts if p))


def assertions(results: list[ExecutionResult]) -> list[bool]:
    return [
        s.result.assertion
        for r in results
        for s in r.steps
        if s.action.kind is ActionKind.ASSERT_TEXT and s.result.assertion is not None
    ]


def has_observations(results: list[ExecutionResult]) -> bool:
    """True if at least one scenario produced any real observation of the application."""
    return any(any(s.result.ok for s in r.steps) or r.final_text.strip() for r in results)


def render(pairs: list[tuple[Scenario, ExecutionResult]]) -> str:
    out: list[str] = []
    for i, (scenario, r) in enumerate(pairs, start=1):
        out.append(f"### Scenario {i} ({scenario.kind.value})")
        out.append(f"Goal: {scenario.goal}")
        done = {True: "yes", False: "NO (blocked)", None: "unknown"}[r.completed]
        out.append(
            f"Ended: {r.finished_reason.value}; agent completed the test: {done}; "
            f"{len(r.steps)} actions"
        )
        if r.error:
            out.append(f"Error: {r.error}")
        if r.summary:
            out.append(f"Agent's account: {r.summary}")
        out.append("Actions:")
        for s in r.steps:
            status = "ok" if s.result.ok else "FAILED"
            line = f"  {s.index}. {s.action.short()} -> {status}: {s.result.message}"
            if s.target:
                line = (
                    f"  {s.index}. {s.action.kind.value} on {s.target} -> "
                    f"{status}: {s.result.message}"
                )
            out.append(line)
            if s.text_excerpt and s.action.kind is not ActionKind.DONE:
                out.append(f"     page text: {s.text_excerpt[:MAX_STEP_TEXT]!r}")
        if r.final_text:
            out.append(f"Final page ({r.final_url}) text:\n{r.final_text[:MAX_FINAL_TEXT]}")
        for label, items in (
            ("Console errors", r.console_errors),
            ("Failed network requests", r.failed_requests),
            ("Dialogs shown", r.dialogs),
            ("Blocked navigations", r.blocked_navigations),
        ):
            if items:
                out.append(f"{label}: " + " ; ".join(items[:6]))
        out.append("Reproduction: " + " -> ".join(repro_steps(r)[:12]))
        out.append("")
    return "\n".join(out)
