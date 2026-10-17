"""Verifier: expected vs observed -> passed / failed / unverified, with mechanical guard rails.

The model proposes a verdict. Code then checks it against the recorded evidence so the final
result never rests on the model's word alone:

* a passed/failed verdict must quote text that really appears in the evidence (or be backed by
  an explicit ``assert_text`` result of the same polarity), otherwise it becomes unverified;
* a pass requires that the agent actually carried out the main scenario;
* behaviour that cannot be seen through the browser is never reported as passed;
* nothing is verified from nothing: if no observation exists, no model call is made.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from specpilot.llm.base import LLMClient
from specpilot.report.repro import repro_steps
from specpilot.schemas import (
    Criterion,
    CriterionVerdict,
    ExecutionResult,
    FinishReason,
    Priority,
    Scenario,
    ScenarioKind,
    ScenarioOutcome,
    Severity,
    Verdict,
)
from specpilot.verify.evidence import assertions, corpus, has_observations, norm, render
from specpilot.verify.prompts import VERIFY_SYSTEM, build_verify_prompt

_DEFAULT_SEVERITY = {
    Priority.HIGH: Severity.HIGH,
    Priority.MEDIUM: Severity.MEDIUM,
    Priority.LOW: Severity.LOW,
}


class RawVerdict(BaseModel):
    verdict: Verdict
    confidence: float = Field(default=0.5, ge=0, le=1)
    expected: str = ""
    observed: str = ""
    observed_quote: str = ""
    reasoning: str = ""
    defect_title: str = ""
    severity: Severity | None = None
    deciding_scenario: int = Field(default=1, ge=1)
    unverified_reason: str = ""
    limitation: str = ""


def outcome_of(
    scenario: Scenario, r: ExecutionResult, replay_of: str | None = None
) -> ScenarioOutcome:
    shots = [s.screenshot for s in r.steps if s.screenshot]
    if r.final_screenshot and r.final_screenshot not in shots:
        shots.append(r.final_screenshot)
    return ScenarioOutcome(
        kind=scenario.kind,
        goal=scenario.goal,
        finished_reason=r.finished_reason,
        completed=r.completed,
        summary=r.summary,
        error=r.error,
        steps=len(r.steps),
        final_url=r.final_url,
        screenshots=shots,
        repro_steps=repro_steps(r),
        replay_of=replay_of,
    )


class Verifier:
    def __init__(
        self,
        llm: LLMClient,
        model: str | None = None,
        images: int = 2,
        read_image: object | None = None,
    ) -> None:
        self.llm = llm
        self.model = model
        self.images = images
        self._read_image = read_image  # callable(relative_path) -> bytes | None

    # ------------------------------------------------------------------

    def verify(
        self,
        criterion: Criterion,
        pairs: list[tuple[Scenario, ExecutionResult]],
        replay_of: str | None = None,
    ) -> CriterionVerdict:
        results = [r for _, r in pairs]
        base = self._base(criterion, pairs, replay_of)

        if not has_observations(results):
            reasons = [r.error for r in results if r.error] or ["the agent observed nothing"]
            return self._unverified(base, "No evidence was collected: " + "; ".join(reasons))

        raw = self.llm.complete_json(
            system=VERIFY_SYSTEM,
            user=build_verify_prompt(criterion, render(pairs)),
            schema=RawVerdict,
            images=self._pictures(results),
            stage="verify",
            model=self.model,
        )
        return self._apply_guards(criterion, pairs, base, raw)

    # ------------------------------------------------------------------

    def _base(
        self,
        c: Criterion,
        pairs: list[tuple[Scenario, ExecutionResult]],
        replay_of: str | None,
    ) -> CriterionVerdict:
        results = [r for _, r in pairs]
        return CriterionVerdict(
            criterion_id=c.id,
            requirement_id=c.requirement_id,
            statement=c.statement,
            expected=c.expected_outcome,
            priority=c.priority,
            source_excerpt=c.source_excerpt,
            excerpt_verified=c.excerpt_verified,
            verdict=Verdict.UNVERIFIED,
            console_errors=_dedupe(e for r in results for e in r.console_errors),
            failed_requests=_dedupe(e for r in results for e in r.failed_requests),
            scenarios=[outcome_of(s, r, replay_of) for s, r in pairs],
            limitation=c.verifiability_note if c.verifiability == "limited" else "",
        )

    @staticmethod
    def _unverified(v: CriterionVerdict, reason: str, note: str | None = None) -> CriterionVerdict:
        v.verdict = Verdict.UNVERIFIED
        v.unverified_reason = reason
        v.severity = None
        v.confirmed = None
        if note:
            v.notes.append(note)
        return v

    def _pictures(self, results: list[ExecutionResult]) -> list[bytes] | None:
        if not self.images or self._read_image is None:
            return None
        shots = [r.final_screenshot for r in results if r.final_screenshot][-self.images :]
        data = [b for p in shots if (b := self._read_image(p))]  # type: ignore[operator]
        return data or None

    def _apply_guards(
        self,
        c: Criterion,
        pairs: list[tuple[Scenario, ExecutionResult]],
        v: CriterionVerdict,
        raw: RawVerdict,
    ) -> CriterionVerdict:
        results = [r for _, r in pairs]
        v.confidence = raw.confidence
        v.expected = raw.expected or c.expected_outcome
        v.observed = raw.observed
        v.reasoning = raw.reasoning
        v.observed_quote = raw.observed_quote.strip()
        v.limitation = raw.limitation or v.limitation
        verdict = raw.verdict

        quote = norm(v.observed_quote)
        v.quote_grounded = bool(quote) and quote in corpus(results)
        checks = assertions(results)
        backed = (verdict is Verdict.PASSED and True in checks) or (
            verdict is Verdict.FAILED and False in checks
        )

        if verdict is not Verdict.UNVERIFIED and not (v.quote_grounded or backed):
            return self._unverified(
                v,
                raw.unverified_reason
                or "The verdict could not be tied to recorded evidence (the quoted text was "
                "not found in what the browser observed).",
                f"Model proposed '{verdict.value}' but its quote was not in the evidence.",
            )

        if verdict is Verdict.PASSED:
            main = next((r for s, r in pairs if s.kind is ScenarioKind.NORMAL), results[0])
            if main.completed is not True or main.finished_reason is not FinishReason.DONE:
                return self._unverified(
                    v,
                    "The agent did not complete the main scenario, so a pass cannot be claimed.",
                    "Downgraded from passed: main scenario incomplete.",
                )
            if c.verifiability == "limited":
                return self._unverified(
                    v,
                    "Only partly observable through the browser: " + (c.verifiability_note or ""),
                    "Downgraded from passed: criterion is only partly verifiable via the UI.",
                )
            v.verdict = Verdict.PASSED
            v.evidence_screenshots = _last_shots(results)
            return v

        if verdict is Verdict.FAILED:
            index = min(max(raw.deciding_scenario, 1), len(pairs)) - 1
            scenario, deciding = pairs[index]
            v.verdict = Verdict.FAILED
            v.severity = raw.severity or _DEFAULT_SEVERITY[c.priority]
            v.defect_title = raw.defect_title or f"{c.statement} - not met"
            v.repro_steps = repro_steps(deciding)
            v.evidence_screenshots = _last_shots([deciding])
            v.notes.append(f"Deciding scenario: {index + 1} ({scenario.kind.value}).")
            return v

        return self._unverified(
            v, raw.unverified_reason or raw.reasoning or "The evidence was inconclusive."
        )


def _dedupe(items: object) -> list[str]:
    seen: dict[str, None] = {}
    for item in items:  # type: ignore[attr-defined]
        seen.setdefault(str(item), None)
    return list(seen)[:12]


def _last_shots(results: list[ExecutionResult], limit: int = 3) -> list[str]:
    shots: list[str] = []
    for r in results:
        step_shots = [s.screenshot for s in r.steps if s.screenshot]
        shots += step_shots[-limit:]
        if r.final_screenshot:
            shots.append(r.final_screenshot)
    return list(dict.fromkeys(shots))[-limit:]
