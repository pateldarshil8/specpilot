from factories import criterion

from specpilot.llm import LLMError, MockLLM
from specpilot.plan.planner import BATCH_SIZE, RawPlans, ScenarioPlanner
from specpilot.schemas import CriterionPlan, Scenario, ScenarioKind


def plan_for(cid: str, *scenarios: Scenario) -> CriterionPlan:
    return CriterionPlan(criterion_id=cid, scenarios=list(scenarios))


def test_happy_path_first_trimmed_and_deduplicated():
    raw = RawPlans(
        plans=[
            plan_for(
                "R1.C1",
                Scenario(kind=ScenarioKind.EDGE, goal="Enter 1"),
                Scenario(kind=ScenarioKind.NEGATIVE, goal="Enter 0"),
                Scenario(kind=ScenarioKind.NORMAL, goal="Enter 5"),
                Scenario(kind=ScenarioKind.NORMAL, goal="  enter   5 "),  # duplicate
            )
        ]
    )
    llm = MockLLM({"RawPlans": [raw]})
    plan = ScenarioPlanner(llm, model="m", max_scenarios=3).plan("http://app", [criterion()])
    goals = [s.goal for s in plan.for_criterion("R1.C1")]
    assert goals == ["Enter 5", "Enter 1", "Enter 0"]  # normal first, no duplicate, max 3
    assert (llm.calls[0].stage, llm.calls[0].model) == ("plan", "m")


def test_criteria_are_batched_into_few_calls():
    criteria = [criterion(id=f"R1.C{i}") for i in range(1, BATCH_SIZE + 2)]
    raw = [
        RawPlans(plans=[plan_for(c.id, Scenario(goal=f"g {c.id}")) for c in criteria[:BATCH_SIZE]]),
        RawPlans(plans=[plan_for(criteria[-1].id, Scenario(goal="last"))]),
    ]
    llm = MockLLM({"RawPlans": raw})
    plan = ScenarioPlanner(llm).plan("http://app", criteria)
    assert len(llm.calls) == 2 and len(plan.plans) == len(criteria)


def test_missing_unknown_or_failed_plans_fall_back_to_a_default_scenario():
    raw = RawPlans(plans=[plan_for("NOT.THERE", Scenario(goal="x"))])
    plan = ScenarioPlanner(MockLLM({"RawPlans": [raw]})).plan("http://app", [criterion()])
    (scenario,) = plan.for_criterion("R1.C1")
    assert "Quantity below 1 is rejected" in scenario.goal and scenario.kind is ScenarioKind.NORMAL


def test_a_failing_model_call_does_not_stop_planning():
    def boom(system, user, images, schema):
        raise LLMError("rate limited")

    plan = ScenarioPlanner(MockLLM({"RawPlans": boom})).plan("http://app", [criterion()])
    assert len(plan.for_criterion("R1.C1")) == 1


def test_prompt_carries_prd_wording_and_limits():
    llm = MockLLM({"RawPlans": [RawPlans()]})
    c = criterion(source_excerpt="Quantity must be at least 1.")
    ScenarioPlanner(llm, max_scenarios=2).plan("http://app", [c])
    prompt = llm.calls[0].user
    assert "http://app" in prompt and "Quantity must be at least 1." in prompt
    assert "Maximum scenarios per criterion: 2" in prompt
