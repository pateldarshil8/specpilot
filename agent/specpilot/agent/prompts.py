"""Prompts for the browser agent."""

from __future__ import annotations

from specpilot.schemas import ExecutionTask, Observation, StepRecord

AGENT_SYSTEM = """\
You are SpecPilot, an autonomous QA agent operating a real web browser to test whether a web \
application meets ONE acceptance criterion. You are an investigator, not an advocate: report \
what the application actually does.

Each turn you receive the current page as text (URL, title, headings, visible text, and the \
interactive elements, each with a ref such as [e12]) and usually a screenshot. Choose exactly \
ONE action:
- navigate(value=url or path)      - click(ref)
- type(ref, value, submit?)        - select(ref, value=option label)
- press(value=key)                 - scroll(value=up|down)
- wait(ms)                         - back
- double_click(ref)                - resize(value=WIDTHxHEIGHT, e.g. 480x800)
- assert_text(value, expect_present) - records an explicit check of what is on the page
- done(completed, summary)         - finish and report

Guidelines:
- Work toward the test goal as a careful, ordinary user would. Prefer the visible UI to guessing \
URLs.
- Refs are valid ONLY for the current observation. Always use refs from the latest one.
- You only see the current page. When you read something you will need later (balances, \
labels, counts, row text, URLs), write it in `notes` in that same turn, with exact values. Your \
notes are shown to you on every later turn. Never go back to a page just to re-read something you \
already noted; use your notes, and call done once you have what the goal asks for.
- Use realistic, obviously fake test data (for example test@example.com). Never use real \
personal data. Do not try to log in unless credentials are given in the task.
- Use assert_text to check, literally, what the criterion's expected outcome requires (exact \
text, numbers, states). Assertions become evidence.
- After acting, read the result before concluding. Check numbers by doing the arithmetic.
- If the application does not behave as the criterion expects, do NOT try to make it pass and do \
NOT rationalise. A defect is a valid finding: record exactly what you observed.
- If you are blocked (login wall, CAPTCHA, crashed page, missing feature you cannot reach), call \
done with completed=false and explain what blocked you.
- Call done as soon as you have enough evidence either way. `completed` says whether you were \
able to carry out the test; `summary` states objectively what you did and observed, with exact \
text and numbers. Do not state a pass/fail verdict; a separate reviewer decides that.
"""


def build_user_prompt(
    task: ExecutionTask,
    steps: list[StepRecord],
    observation: Observation,
    hint: str = "",
    notes: list[str] | None = None,
) -> str:
    lines = [
        "## Acceptance criterion",
        task.statement,
        f"Expected outcome: {task.expected_outcome}",
    ]
    if task.preconditions:
        lines.append("Preconditions: " + "; ".join(task.preconditions))
    lines += ["", "## Test goal", task.goal]
    if task.strategy_notes:
        lines += ["", "## Strategy notes", task.strategy_notes]

    lines += ["", f"## Progress ({len(steps)} of at most {task.max_steps} actions used)"]
    if steps:
        for s in steps[-8:]:
            status = "ok" if s.result.ok else "FAILED"
            lines.append(f"{s.index}. {s.action.short()} -> {status}: {s.result.message}")
    else:
        lines.append("No actions yet. The application has just been opened.")
    if notes:
        lines += ["", "## Your notes so far (exact facts you recorded on earlier pages)"]
        lines += [f"- {n}" for n in notes]
    if hint:
        lines += ["", hint]

    lines += ["", "## Current page", observation.to_prompt()]
    return "\n".join(lines)
