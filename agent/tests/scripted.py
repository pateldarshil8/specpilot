"""A fully scripted audit (one criterion that passes) for API and runner tests."""

from __future__ import annotations

from factories import criterion
from helpers import decision, ref_in

from specpilot.llm import MockLLM
from specpilot.plan.planner import RawPlans
from specpilot.schemas import (
    ActionKind,
    CriterionPlan,
    ParsedSpec,
    Requirement,
    Scenario,
    Verdict,
)
from specpilot.verify.verifier import RawVerdict

MESSAGE = "Quantity must be at least 1"


def spec_json() -> str:
    c = criterion(
        id="R1.C1", requirement_id="R1", statement="Rejects zero", expected_outcome=MESSAGE
    )
    spec = ParsedSpec(
        title="Fixture Shop", requirements=[Requirement(id="R1", title="Cart", criteria=[c])]
    )
    return spec.model_dump_json()


def scripted_llm() -> MockLLM:
    return MockLLM(
        {
            "RawPlans": [
                RawPlans(
                    plans=[CriterionPlan(criterion_id="R1.C1", scenarios=[Scenario(goal="go")])]
                )
            ],
            "AgentDecision": [
                lambda s, u, i, sc: decision(ActionKind.TYPE, ref=ref_in(u, "Quantity"), value="0"),
                lambda s, u, i, sc: decision(ActionKind.CLICK, ref=ref_in(u, "Add to cart")),
                decision(ActionKind.ASSERT_TEXT, value=MESSAGE),
                decision(ActionKind.DONE, completed=True, summary="saw it"),
            ],
            "RawVerdict": [
                RawVerdict(
                    verdict=Verdict.PASSED, expected="e", observed="o", observed_quote=MESSAGE
                )
            ],
        }
    )
