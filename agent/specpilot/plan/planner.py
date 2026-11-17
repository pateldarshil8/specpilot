"""Scenario planner: one cheap batched model call per few criteria."""

from __future__ import annotations

from pydantic import BaseModel, Field

from specpilot.llm.base import LLMClient, LLMError
from specpilot.plan.prompts import PLAN_SYSTEM, build_plan_prompt
from specpilot.schemas import (
    AuditPlan,
    Criterion,
    CriterionPlan,
    Scenario,
    ScenarioKind,
)

BATCH_SIZE = 8  # criteria per model call; the system prompt is cached across batches


class RawPlans(BaseModel):
    plans: list[CriterionPlan] = Field(default_factory=list)


def default_scenario(criterion: Criterion) -> Scenario:
    """Fallback used when the planner returns nothing usable for a criterion."""
    goal = (
        f"Test this requirement as a user would: {criterion.statement}\n"
        f"Expected outcome: {criterion.expected_outcome}\n"
        "Carry it out in the application, then report exactly what you observed."
    )
    return Scenario(kind=ScenarioKind.NORMAL, goal=goal, rationale="default scenario")


class ScenarioPlanner:
    def __init__(
        self,
        llm: LLMClient,
        model: str | None = None,
        max_scenarios: int = 3,
    ) -> None:
        self.llm = llm
        self.model = model
        self.max_scenarios = max(1, max_scenarios)

    def plan(self, app_url: str, criteria: list[Criterion]) -> AuditPlan:
        plans: dict[str, CriterionPlan] = {}
        for start in range(0, len(criteria), BATCH_SIZE):
            batch = criteria[start : start + BATCH_SIZE]
            try:
                raw = self._ask(app_url, batch)
            except LLMError:
                raw = RawPlans()  # fall back to default scenarios for this batch
            known = {c.id for c in batch}
            for p in raw.plans:
                if p.criterion_id in known and p.criterion_id not in plans:
                    plans[p.criterion_id] = p

        result: list[CriterionPlan] = []
        for c in criteria:
            scenarios = self._clean(plans[c.id].scenarios) if c.id in plans else []
            if not scenarios:
                scenarios = [default_scenario(c)]
            result.append(CriterionPlan(criterion_id=c.id, scenarios=scenarios))
        return AuditPlan(plans=result)

    def _ask(self, app_url: str, batch: list[Criterion]) -> RawPlans:
        items = [
            {
                "id": c.id,
                "priority": c.priority.value,
                "statement": c.statement,
                "expected": c.expected_outcome,
                "excerpt": c.source_excerpt,
                "preconditions": "; ".join(c.preconditions),
                "note": c.verifiability_note if c.verifiability == "limited" else "",
            }
            for c in batch
        ]
        return self.llm.complete_json(
            system=PLAN_SYSTEM,
            user=build_plan_prompt(app_url, items, self.max_scenarios),
            schema=RawPlans,
            stage="plan",
            model=self.model,
        )

    def _clean(self, scenarios: list[Scenario]) -> list[Scenario]:
        seen: set[str] = set()
        out: list[Scenario] = []
        for s in scenarios:
            goal = s.goal.strip()
            key = " ".join(goal.lower().split())
            if not goal or key in seen:
                continue
            seen.add(key)
            out.append(
                Scenario(
                    kind=s.kind,
                    goal=goal,
                    rationale=s.rationale.strip(),
                    changes_data=s.changes_data,
                )
            )
        # the happy path always runs first; trim to budget
        out.sort(key=lambda s: s.kind is not ScenarioKind.NORMAL)
        return out[: self.max_scenarios]
