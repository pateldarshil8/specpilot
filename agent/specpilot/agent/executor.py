"""The browser agent loop: observe -> decide -> act -> observe, with budgets and loop detection."""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable

from specpilot.agent.evidence import EvidenceWriter
from specpilot.agent.prompts import AGENT_SYSTEM, build_user_prompt
from specpilot.browser import BrowserError, BrowserSession, execute_action
from specpilot.config import Settings
from specpilot.llm.base import LLMClient, LLMError
from specpilot.schemas import (
    ActionKind,
    ActionResult,
    AgentDecision,
    ExecutionResult,
    ExecutionTask,
    FinishReason,
    Observation,
    StepRecord,
)

MAX_CONSECUTIVE_FAILURES = 6
LOOP_THRESHOLD = 3  # identical (page state, action) pairs before the agent is warned
LOOP_HINT = (
    "WARNING: you are repeating the same action on an unchanged page. Everything you already "
    "recorded is in your notes above. Try a different approach, or call done now and report "
    "what you observed."
)
MAX_NOTE_CHARS = 600  # one step's note
MAX_NOTES_TOTAL = 4000  # oldest notes are dropped beyond this


def _excerpt(observation: Observation, limit: int = 600) -> str:
    return observation.visible_text[:limit]


def _target(observation: Observation, ref: str | None) -> str:
    """Readable description of the element a ref pointed at, e.g. 'button "Add to cart"'."""
    if not ref:
        return ""
    for el in observation.elements:
        if el.ref == ref:
            label = el.role or el.tag
            return f'{label} "{el.name}"' if el.name else label
    return ""


def _remember(notes: list[str], note: str) -> None:
    """Keep the agent's own record of what it read, bounded so the prompt stays small."""
    text = " ".join(note.split())[:MAX_NOTE_CHARS]
    if not text or text in notes:
        return
    notes.append(text)
    while len(notes) > 1 and sum(len(n) for n in notes) > MAX_NOTES_TOTAL:
        notes.pop(0)


class Executor:
    def __init__(
        self,
        llm: LLMClient,
        session: BrowserSession,
        settings: Settings,
        evidence: EvidenceWriter | None = None,
        on_step: Callable[[StepRecord], None] | None = None,
    ) -> None:
        self.llm = llm
        self.session = session
        self.settings = settings
        self.evidence = evidence
        self.on_step = on_step

    def run(self, task: ExecutionTask) -> ExecutionResult:
        started = time.monotonic()
        steps: list[StepRecord] = []
        finished = FinishReason.MAX_STEPS
        completed: bool | None = None
        summary = ""
        error: str | None = None
        observation: Observation | None = None

        try:
            self.session.begin(task.criterion_id)
            observation = self.session.observe(0)
            finished, completed, summary, error, observation = self._loop(
                task, steps, observation, started
            )
        except BrowserError as exc:
            finished, error = FinishReason.ERROR, str(exc)

        result = self._result(
            task, steps, finished, completed, summary, error, observation, started
        )
        if self.evidence:
            self.evidence.write_result(result)
        return result

    def _loop(
        self,
        task: ExecutionTask,
        steps: list[StepRecord],
        observation: Observation,
        started: float,
    ) -> tuple[FinishReason, bool | None, str, str | None, Observation]:
        seen: Counter[tuple[object, ...]] = Counter()
        loop_warnings = 0
        consecutive_failures = 0
        hint = ""
        notes: list[str] = []

        for index in range(1, task.max_steps + 1):
            if time.monotonic() - started > self.settings.criterion_timeout_s:
                return (
                    FinishReason.TIMEOUT,
                    None,
                    "",
                    "Per-criterion time budget exhausted.",
                    observation,
                )

            shot = self.session.last_screenshot
            shots = [shot] if (self._use_vision() and shot) else None
            try:
                decision = self.llm.complete_json(
                    system=AGENT_SYSTEM,
                    user=build_user_prompt(task, steps, observation, hint, notes),
                    schema=AgentDecision,
                    images=shots,
                    stage="agent",
                    model=self.settings.model_for("agent"),
                )
            except LLMError as exc:
                return FinishReason.ERROR, None, "", str(exc), observation
            hint = ""
            action = decision.action
            _remember(notes, decision.notes)

            if action.kind is ActionKind.DONE:
                self._record(
                    steps,
                    StepRecord(
                        index=index,
                        thought=decision.thought,
                        action=action,
                        result=ActionResult(ok=True, message="Agent finished."),
                        url=observation.url,
                        title=observation.title,
                        screenshot=observation.screenshot_path,
                        text_excerpt=_excerpt(observation),
                    ),
                    task,
                )
                completed = True if action.completed is None else action.completed
                return FinishReason.DONE, completed, action.summary or "", None, observation

            key = (
                observation.url,
                hash(observation.visible_text[:3000]),
                action.kind,
                action.ref,
                action.value,
            )
            seen[key] += 1
            if seen[key] >= LOOP_THRESHOLD:
                loop_warnings += 1
                if loop_warnings >= 2:
                    return (
                        FinishReason.LOOP,
                        None,
                        "",
                        "The agent kept repeating the same action without progress.",
                        observation,
                    )
                hint = LOOP_HINT

            target = _target(observation, action.ref)
            result = execute_action(self.session, action)
            consecutive_failures = 0 if result.ok else consecutive_failures + 1
            try:
                observation = self.session.observe(index)
            except BrowserError as exc:
                return FinishReason.ERROR, None, "", str(exc), observation

            self._record(
                steps,
                StepRecord(
                    index=index,
                    thought=decision.thought,
                    action=action,
                    result=result,
                    target=target,
                    url=observation.url,
                    title=observation.title,
                    screenshot=observation.screenshot_path,
                    text_excerpt=_excerpt(observation),
                    new_console_errors=observation.console_errors,
                    new_failed_requests=observation.failed_requests,
                    dialogs=observation.dialogs,
                ),
                task,
            )
            if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                return (
                    FinishReason.ERROR,
                    None,
                    "",
                    f"{MAX_CONSECUTIVE_FAILURES} actions in a row failed.",
                    observation,
                )

        return FinishReason.MAX_STEPS, None, "", None, observation

    # ----- helpers -----------------------------------------------------------

    def _use_vision(self) -> bool:
        return self.settings.use_vision and self.session.last_screenshot is not None

    def _record(self, steps: list[StepRecord], record: StepRecord, task: ExecutionTask) -> None:
        steps.append(record)
        if self.evidence:
            self.evidence.write_step(task.criterion_id, record)
        if self.on_step:
            self.on_step(record)

    def _result(
        self,
        task: ExecutionTask,
        steps: list[StepRecord],
        finished: FinishReason,
        completed: bool | None,
        summary: str,
        error: str | None,
        observation: Observation | None,
        started: float,
    ) -> ExecutionResult:
        return ExecutionResult(
            criterion_id=task.criterion_id,
            goal=task.goal,
            steps=steps,
            finished_reason=finished,
            completed=completed,
            summary=summary,
            error=error,
            final_url=observation.url if observation else "",
            final_title=observation.title if observation else "",
            final_text=observation.visible_text[:3000] if observation else "",
            final_screenshot=observation.screenshot_path if observation else None,
            console_errors=list(self.session.console_errors),
            failed_requests=list(self.session.failed_requests),
            dialogs=list(self.session.dialogs),
            blocked_navigations=list(self.session.blocked),
            duration_s=round(time.monotonic() - started, 2),
        )
