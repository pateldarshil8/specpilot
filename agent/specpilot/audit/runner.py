"""Orchestrates a full audit: plan -> execute -> verify -> confirm -> report.

Resilience rules:
* every criterion gets a fresh browser context, so one broken page cannot poison the next;
* any failure while testing one criterion is recorded as *unverified* with the reason, and the
  run carries on (a crashed browser is restarted);
* each verdict is written to disk as soon as it is known, so ``--resume`` can continue after a
  crash and nothing is lost;
* a cost budget (or a cancel request) stops new work cleanly and marks the rest unverified.

Progress is reported two ways: ``progress`` receives human-readable lines (used by the CLI) and
``on_event`` receives small structured dicts (used by the API to stream a live view).
"""

from __future__ import annotations

import shlex
import subprocess
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from specpilot.agent import EvidenceWriter, Executor
from specpilot.audit.store import RunStore
from specpilot.browser import BrowserError, BrowserSession
from specpilot.config import Settings
from specpilot.llm.base import LLMClient, LLMError
from specpilot.llm.pricing import load_prices, spent_usd
from specpilot.plan import ScenarioPlanner
from specpilot.report.builder import build_report
from specpilot.schemas import (
    AuditPlan,
    Criterion,
    CriterionVerdict,
    ExecutionResult,
    ExecutionTask,
    FinishReason,
    ParsedSpec,
    RunReport,
    Scenario,
    ScenarioKind,
    StepRecord,
    Verdict,
    utcnow,
)
from specpilot.verify import Verifier
from specpilot.verify.verifier import outcome_of

Progress = Callable[[str], None]
Event = dict[str, Any]
EventSink = Callable[[Event], None]
StopCheck = Callable[[], bool]


def select_criteria(spec: ParsedSpec, only: list[str] | None, limit: int | None) -> list[Criterion]:
    criteria = spec.all_criteria()
    if only:
        wanted = {o.strip() for o in only if o.strip()}
        criteria = [c for c in criteria if c.id in wanted or c.requirement_id in wanted]
    return criteria[:limit] if limit else criteria


def _in_spec_order(
    criteria: list[Criterion], verdicts: list[CriterionVerdict]
) -> list[CriterionVerdict]:
    by_id = {v.criterion_id: v for v in verdicts}
    return [by_id[c.id] for c in criteria if c.id in by_id]


class AuditRunner:
    def __init__(
        self,
        settings: Settings,
        llm: LLMClient,
        run_dir: Path,
        target_url: str,
        progress: Progress | None = None,
        resume: bool = False,
        on_event: EventSink | None = None,
        should_stop: StopCheck | None = None,
    ) -> None:
        self.settings = settings
        self.llm = llm
        self.run_dir = run_dir
        self.url = target_url
        self.say: Progress = progress or (lambda _msg: None)
        self.resume = resume
        self.on_event = on_event
        self.should_stop = should_stop
        self._current = ""
        self._reset_warned = False
        self.store = RunStore(run_dir)
        self.prices = load_prices(settings.pricing_file)
        self.verifier = Verifier(
            llm,
            model=settings.model_for("verify"),
            images=settings.verifier_images if settings.use_vision else 0,
            read_image=self.store.read_bytes,
        )

    # ------------------------------------------------------------------

    def _emit(self, kind: str, **data: Any) -> None:
        if self.on_event is None:
            return
        try:
            self.on_event({"type": kind, **data})
        except Exception:  # noqa: BLE001 - a broken listener must never break the audit
            pass

    def _stopped(self) -> bool:
        return bool(self.should_stop and self.should_stop())

    def _on_step(self, record: StepRecord) -> None:
        self._emit(
            "step",
            criterion_id=self._current,
            index=record.index,
            action=record.action.kind.value,
            target=record.target,
            thought=record.thought[:240],
            ok=record.result.ok,
            message=record.result.message[:240],
            url=record.url,
            screenshot=record.screenshot,
        )

    def run(
        self,
        spec: ParsedSpec,
        only: list[str] | None = None,
        limit: int | None = None,
    ) -> RunReport:
        started = utcnow()
        run_id = self.run_dir.name or uuid.uuid4().hex[:8]
        criteria = select_criteria(spec, only, limit)
        notes: list[str] = []
        if not criteria:
            raise ValueError("No criteria selected: nothing to test.")
        self.store.save_spec(spec)

        self._emit("started", total=len(criteria), target_url=self.url)
        plan = self._plan(criteria)
        verdicts: list[CriterionVerdict] = []
        budget_hit = False
        cancelled = False

        # Checks that change application state run last, so they cannot corrupt the data that
        # read-only checks (balances, seed records, history) depend on.
        order = sorted(
            range(len(criteria)),
            key=lambda i: (plan.changes_data(criteria[i].id), i),
        )
        ordered = [criteria[i] for i in order]
        total = len(ordered)

        with BrowserSession(self.settings, self.url, evidence_root=self.run_dir) as session:
            executor = Executor(
                self.llm,
                session,
                self.settings,
                evidence=EvidenceWriter(self.run_dir),
                on_step=self._on_step,
            )
            for n, criterion in enumerate(ordered, start=1):
                cached = self.store.load_verdict(criterion.id) if self.resume else None
                if cached is not None:
                    verdicts.append(cached)
                    self.say(f"[{n}/{total}] {criterion.id}: resumed ({cached.verdict.value})")
                    self._emit("criterion_finished", **self._summary(n, total, cached))
                    continue
                if cancelled or self._stopped():
                    cancelled = True
                    verdict = self._skipped(
                        criterion, "The run was cancelled before this criterion."
                    )
                elif budget_hit or self._over_budget():
                    budget_hit = True
                    verdict = self._skipped(
                        criterion, "The cost budget was reached before this criterion."
                    )
                else:
                    self.say(f"[{n}/{total}] {criterion.id}: {criterion.statement[:80]}")
                    self._current = criterion.id
                    self._emit(
                        "criterion_started",
                        criterion_id=criterion.id,
                        index=n,
                        total=total,
                        statement=criterion.statement,
                    )
                    verdict = self._audit_one(
                        session, executor, criterion, plan.for_criterion(criterion.id)
                    )
                self.store.save_verdict(verdict)
                verdicts.append(verdict)
                self.say(
                    f"    -> {verdict.verdict.value}"
                    + (f" ({verdict.defect_title})" if verdict.defect_title else "")
                )
                self._emit("criterion_finished", **self._summary(n, total, verdict))

        verdicts = _in_spec_order(criteria, verdicts)

        if cancelled:
            notes.append("The run was cancelled; remaining criteria were not tested.")
        if budget_hit:
            notes.append(
                f"Cost budget of ${self.settings.max_cost_usd} reached; "
                "remaining criteria were skipped."
            )
        report = build_report(
            run_id=run_id,
            target_url=self.url,
            spec=spec,
            verdicts=verdicts,
            started_at=started,
            usage=self.llm.usage,
            pricing_file=self.settings.pricing_file,
            notes=notes,
        )
        self.store.save_report(report)
        self._emit("finished", cancelled=cancelled, budget_hit=budget_hit)
        return report

    @staticmethod
    def _summary(index: int, total: int, verdict: CriterionVerdict) -> dict[str, Any]:
        return {
            "criterion_id": verdict.criterion_id,
            "index": index,
            "total": total,
            "verdict": verdict.verdict.value,
            "defect_title": verdict.defect_title,
            "severity": verdict.severity.value if verdict.severity else None,
            "unverified_reason": verdict.unverified_reason,
            "confirmed": verdict.confirmed,
        }

    # ------------------------------------------------------------------

    def _plan(self, criteria: list[Criterion]) -> AuditPlan:
        if self.resume and (cached := self.store.load_plan()):
            known = {p.criterion_id for p in cached.plans}
            if all(c.id in known for c in criteria):
                return cached
        self.say("Planning test scenarios...")
        self._emit("planning")
        planner = ScenarioPlanner(
            self.llm,
            model=self.settings.model_for("plan"),
            max_scenarios=self.settings.max_scenarios_per_criterion,
        )
        plan = planner.plan(self.url, criteria)
        self.store.save_plan(plan)
        return plan

    def _over_budget(self) -> bool:
        cap = self.settings.max_cost_usd
        return cap is not None and spent_usd(self.llm.usage, self.prices) >= cap

    def _reset(self) -> None:
        """Restore the target's seed data before a scenario, when a reset command is configured."""
        command = self.settings.reset_command
        if not command:
            return
        try:
            done = subprocess.run(  # noqa: S603 - the command is the operator's own setting
                shlex.split(command),
                capture_output=True,
                timeout=self.settings.reset_timeout_s,
                check=False,
            )
            if done.returncode != 0 and not self._reset_warned:
                self._reset_warned = True
                self.say(f"    ! reset command exited with status {done.returncode}")
        except (OSError, subprocess.SubprocessError) as exc:
            if not self._reset_warned:
                self._reset_warned = True
                self.say(f"    ! reset command failed: {exc}")

    def _skipped(self, criterion: Criterion, reason: str) -> CriterionVerdict:
        return self._unverified(criterion, reason)

    def _unverified(self, criterion: Criterion, reason: str) -> CriterionVerdict:
        return CriterionVerdict(
            criterion_id=criterion.id,
            requirement_id=criterion.requirement_id,
            statement=criterion.statement,
            expected=criterion.expected_outcome,
            priority=criterion.priority,
            source_excerpt=criterion.source_excerpt,
            excerpt_verified=criterion.excerpt_verified,
            verdict=Verdict.UNVERIFIED,
            unverified_reason=reason,
        )

    def _task(self, criterion: Criterion, scenario: Scenario, tag: str) -> ExecutionTask:
        return ExecutionTask(
            criterion_id=f"{criterion.id}-{tag}",
            statement=criterion.statement,
            expected_outcome=criterion.expected_outcome,
            goal=scenario.goal,
            preconditions=criterion.preconditions,
            strategy_notes=" ".join(
                ["This is a", scenario.kind.value, "scenario.", scenario.rationale]
            ).strip(),
            max_steps=self.settings.max_steps_per_criterion,
        )

    # ------------------------------------------------------------------

    def _audit_one(
        self,
        session: BrowserSession,
        executor: Executor,
        criterion: Criterion,
        scenarios: list[Scenario],
    ) -> CriterionVerdict:
        try:
            pairs: list[tuple[Scenario, ExecutionResult]] = []
            for i, scenario in enumerate(scenarios, start=1):
                if pairs and self._stopped():
                    break  # cancelled: judge on the scenarios already run
                self._reset()
                result = executor.run(self._task(criterion, scenario, f"s{i}"))
                pairs.append((scenario, result))
                blocked = (
                    result.finished_reason is not FinishReason.DONE or result.completed is False
                )
                if blocked and scenario.kind is ScenarioKind.NORMAL:
                    break  # the main path is blocked; further scenarios would only burn budget
            verdict = self.verifier.verify(criterion, pairs)
            if verdict.verdict is Verdict.FAILED and self.settings.replay_failures:
                verdict = self._confirm(executor, criterion, pairs, verdict)
            return verdict
        except (BrowserError, LLMError) as exc:
            self.say(f"    ! {exc}")
            if isinstance(exc, BrowserError):
                session.close()  # the next criterion relaunches the browser
            return self._unverified(criterion, f"Testing was interrupted: {exc}")
        except Exception as exc:  # noqa: BLE001 - one bad criterion must never end the run
            self.say(f"    ! unexpected error: {exc}")
            return self._unverified(criterion, f"Unexpected error while testing: {exc!r}"[:300])

    def _confirm(
        self,
        executor: Executor,
        criterion: Criterion,
        pairs: list[tuple[Scenario, ExecutionResult]],
        verdict: CriterionVerdict,
    ) -> CriterionVerdict:
        """Re-run the deciding scenario in a fresh browser context and re-verify it."""
        index = 0
        for note in verdict.notes:
            if note.startswith("Deciding scenario:"):
                index = int(note.split(":")[1].split()[0]) - 1
        scenario, first = pairs[min(index, len(pairs) - 1)]
        self.say("    confirming failure with a fresh re-run...")
        self._emit("confirming", criterion_id=criterion.id)
        self._reset()
        rerun = executor.run(self._task(criterion, scenario, f"s{index + 1}-replay"))
        second = self.verifier.verify(criterion, [(scenario, rerun)], replay_of=first.criterion_id)
        verdict.scenarios.extend(second.scenarios)
        if second.verdict is Verdict.FAILED:
            verdict.confirmed = True
            verdict.notes.append("Confirmed: the defect reproduced in a fresh browser session.")
        elif second.verdict is Verdict.PASSED:
            verdict.verdict = Verdict.UNVERIFIED
            verdict.confirmed = False
            verdict.unverified_reason = (
                "The failure did not reproduce on a fresh re-run, so it is reported as "
                "unverified rather than as a defect."
            )
            verdict.severity = None
            verdict.notes.append(
                "First run failed; re-run passed (possible flaky behaviour or agent error)."
            )
        else:
            verdict.confirmed = None
            verdict.notes.append(
                "The re-run was inconclusive; the original failure stands, unconfirmed."
            )
        return verdict


__all__ = ["AuditRunner", "select_criteria", "outcome_of"]
