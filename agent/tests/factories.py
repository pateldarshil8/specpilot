"""Builders for hand-made evidence, so verifier guard rails can be tested without a browser."""

from __future__ import annotations

from specpilot.schemas import (
    Action,
    ActionKind,
    ActionResult,
    Criterion,
    ExecutionResult,
    FinishReason,
    Priority,
    Scenario,
    ScenarioKind,
    StepRecord,
)


def criterion(**kw: object) -> Criterion:
    base: dict[str, object] = {
        "id": "R1.C1",
        "requirement_id": "R1",
        "statement": "Quantity below 1 is rejected",
        "expected_outcome": "The message 'Quantity must be at least 1' is shown",
        "priority": Priority.HIGH,
    }
    return Criterion(**{**base, **kw})  # type: ignore[arg-type]


def step(
    index: int, kind: ActionKind, *, target: str = "", ok: bool = True, **kw: object
) -> StepRecord:
    action_kw = {k: v for k, v in kw.items() if k in Action.model_fields}
    rest = {k: v for k, v in kw.items() if k not in Action.model_fields}
    assertion = rest.pop("assertion", None)
    message = str(rest.pop("message", "ok"))
    return StepRecord(
        index=index,
        action=Action(kind=kind, **action_kw),  # type: ignore[arg-type]
        result=ActionResult(ok=ok, message=message, assertion=assertion),  # type: ignore[arg-type]
        target=target,
        url="http://app.test/",
        **rest,  # type: ignore[arg-type]
    )


def result(
    *,
    text: str = "Quantity must be at least 1",
    completed: bool | None = True,
    finished: FinishReason = FinishReason.DONE,
    steps: list[StepRecord] | None = None,
    summary: str = "Typed 0 and clicked Add. The page showed: Quantity must be at least 1",
    error: str | None = None,
    cid: str = "R1.C1-s1",
) -> ExecutionResult:
    return ExecutionResult(
        criterion_id=cid,
        goal="g",
        steps=steps
        if steps is not None
        else [
            step(1, ActionKind.TYPE, target='input "Quantity"', ref="e1", value="0"),
            step(2, ActionKind.CLICK, target='button "Add to cart"', ref="e2"),
        ],
        finished_reason=finished,
        completed=completed,
        summary=summary,
        error=error,
        final_url="http://app.test/",
        final_text=text,
    )


def scenario(kind: ScenarioKind = ScenarioKind.NORMAL, goal: str = "Do the thing") -> Scenario:
    return Scenario(kind=kind, goal=goal)
