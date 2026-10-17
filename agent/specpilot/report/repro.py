"""Reproduction steps, derived deterministically from what the agent actually did."""

from __future__ import annotations

from specpilot.schemas import ActionKind, ExecutionResult

_SECRET_HINTS = ("password", "passcode", "secret", "token", "card number", "cvv", "ssn")


def _redact(value: str, target: str) -> str:
    low = target.lower()
    return "***" if any(h in low for h in _SECRET_HINTS) else value


def repro_steps(result: ExecutionResult, start_url: str | None = None) -> list[str]:
    """Human-readable, numbered-by-the-renderer steps that replay the scenario."""
    steps: list[str] = []
    first_url = start_url or (result.steps[0].url if result.steps else result.final_url)
    if first_url:
        steps.append(f"Open {first_url} in a fresh browser session.")
    for s in result.steps:
        a, t = s.action, s.target or "the element"
        if not s.result.ok and a.kind is not ActionKind.ASSERT_TEXT:
            continue  # a failed action did not change anything
        if a.kind is ActionKind.NAVIGATE:
            steps.append(f"Go to {a.value}.")
        elif a.kind is ActionKind.CLICK:
            steps.append(f"Click {t}.")
        elif a.kind is ActionKind.TYPE:
            value = _redact(a.value or "", t)
            steps.append(f'Type "{value}" into {t}' + (" and press Enter." if a.submit else "."))
        elif a.kind is ActionKind.SELECT:
            steps.append(f'Select "{a.value}" in {t}.')
        elif a.kind is ActionKind.PRESS:
            steps.append(f"Press {a.value}.")
        elif a.kind is ActionKind.BACK:
            steps.append("Go back one page.")
        elif a.kind is ActionKind.ASSERT_TEXT:
            shows = "shows" if a.expect_present else "does not show"
            steps.append(f'Check that the page {shows} "{a.value}".')
    return steps
