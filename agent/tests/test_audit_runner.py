"""End-to-end audit runs against the fixture site, with a scripted model."""

from __future__ import annotations

import pytest
from helpers import decision, ref_in

from specpilot.audit import AuditRunner
from specpilot.audit.runner import select_criteria
from specpilot.llm import MockLLM
from specpilot.plan.planner import RawPlans
from specpilot.schemas import (
    ActionKind,
    Criterion,
    CriterionPlan,
    ParsedSpec,
    Requirement,
    Scenario,
    Verdict,
)
from specpilot.verify.verifier import RawVerdict

MESSAGE = "Quantity must be at least 1"


def flow(*, done: bool = True):
    """One scenario's worth of agent decisions: enter 0, press Add, check, finish."""
    steps = [
        lambda system, user, images, schema: decision(
            ActionKind.TYPE, ref=ref_in(user, "Quantity"), value="0"
        ),
        lambda system, user, images, schema: decision(
            ActionKind.CLICK, ref=ref_in(user, "Add to cart")
        ),
        decision(ActionKind.ASSERT_TEXT, value=MESSAGE),
        decision(ActionKind.DONE, completed=done, summary=f"The page showed: {MESSAGE}"),
    ]
    return steps


def crit(cid: str, expected: str = MESSAGE) -> Criterion:
    return Criterion(
        id=cid,
        requirement_id=cid.split(".")[0],
        statement=f"Validation for {cid}",
        expected_outcome=expected,
    )


def spec_of(*criteria: Criterion) -> ParsedSpec:
    return ParsedSpec(
        title="Fixture Shop",
        requirements=[Requirement(id="R1", title="Cart", criteria=list(criteria))],
    )


def plans(*cids: str, goals: dict[str, list[str]] | None = None) -> RawPlans:
    goals = goals or {}
    return RawPlans(
        plans=[
            CriterionPlan(
                criterion_id=cid,
                scenarios=[Scenario(goal=g) for g in goals.get(cid, [f"Test {cid}"])],
            )
            for cid in cids
        ]
    )


def verdict(kind: Verdict, **kw) -> RawVerdict:
    return RawVerdict(verdict=kind, expected="e", observed="The page showed: " + MESSAGE, **kw)


def run(settings, site_url, tmp_path, llm, spec, **kw):
    settings.max_steps_per_criterion = 8
    runner = AuditRunner(settings, llm, tmp_path / "run", site_url, resume=kw.pop("resume", False))
    return runner.run(spec, **kw), runner


def test_failure_is_confirmed_by_a_fresh_rerun(settings, site_url, tmp_path):
    llm = MockLLM(
        {
            "RawPlans": [plans("R1.C1")],
            "AgentDecision": flow() + flow(),
            "RawVerdict": [
                verdict(Verdict.FAILED, observed_quote=MESSAGE, defect_title="Wrong message"),
                verdict(Verdict.FAILED, observed_quote=MESSAGE),
            ],
        }
    )
    report, _ = run(
        settings,
        site_url,
        tmp_path,
        llm,
        spec_of(crit("R1.C1", "Message: Please enter a valid quantity")),
    )
    (v,) = report.verdicts
    assert v.verdict is Verdict.FAILED and v.confirmed is True
    assert v.defect_title == "Wrong message"
    assert len(v.scenarios) == 2 and v.scenarios[1].replay_of == "R1.C1-s1"
    assert 'Type "0" into' in " ".join(v.repro_steps)
    assert any((tmp_path / "run" / shot).exists() for shot in v.evidence_screenshots)
    assert (tmp_path / "run" / "verdicts" / "R1.C1.json").exists()
    assert report.cost.total_calls == len(llm.calls)
    stages = {r.stage for r in report.cost.rows}
    assert stages == {"plan", "agent", "verify"}


def test_failure_that_does_not_reproduce_is_not_reported_as_a_defect(settings, site_url, tmp_path):
    llm = MockLLM(
        {
            "RawPlans": [plans("R1.C1")],
            "AgentDecision": flow() + flow(),
            "RawVerdict": [
                verdict(Verdict.FAILED, observed_quote=MESSAGE),
                verdict(Verdict.PASSED, observed_quote=MESSAGE),
            ],
        }
    )
    report, _ = run(settings, site_url, tmp_path, llm, spec_of(crit("R1.C1")))
    (v,) = report.verdicts
    assert v.verdict is Verdict.UNVERIFIED and v.confirmed is False
    assert "did not reproduce" in v.unverified_reason


def test_replay_can_be_disabled(settings, site_url, tmp_path):
    settings.replay_failures = False
    llm = MockLLM(
        {
            "RawPlans": [plans("R1.C1")],
            "AgentDecision": flow(),
            "RawVerdict": [verdict(Verdict.FAILED, observed_quote=MESSAGE)],
        }
    )
    report, _ = run(settings, site_url, tmp_path, llm, spec_of(crit("R1.C1")))
    assert report.verdicts[0].verdict is Verdict.FAILED
    assert report.verdicts[0].confirmed is None and len(report.verdicts[0].scenarios) == 1


def test_a_clean_pass_needs_no_replay(settings, site_url, tmp_path):
    llm = MockLLM(
        {
            "RawPlans": [plans("R1.C1")],
            "AgentDecision": flow(),
            "RawVerdict": [verdict(Verdict.PASSED, observed_quote=MESSAGE)],
        }
    )
    report, _ = run(settings, site_url, tmp_path, llm, spec_of(crit("R1.C1")))
    assert report.verdicts[0].verdict is Verdict.PASSED
    assert report.pass_rate == 1.0 and report.coverage == 1.0
    assert sum(c.stage == "agent" for c in llm.calls) == 4


def test_one_broken_criterion_does_not_stop_the_run(settings, site_url, tmp_path, monkeypatch):
    from specpilot.audit import runner as runner_mod

    original = runner_mod.Executor.run

    def flaky(self, task):
        if "BOOM" in task.goal:
            raise RuntimeError("renderer crashed")
        return original(self, task)

    monkeypatch.setattr(runner_mod.Executor, "run", flaky)
    llm = MockLLM(
        {
            "RawPlans": [plans("R1.C1", "R1.C2", goals={"R1.C1": ["BOOM"]})],
            "AgentDecision": flow(),
            "RawVerdict": [verdict(Verdict.PASSED, observed_quote=MESSAGE)],
        }
    )
    report, _ = run(settings, site_url, tmp_path, llm, spec_of(crit("R1.C1"), crit("R1.C2")))
    first, second = report.verdicts
    assert first.verdict is Verdict.UNVERIFIED and "renderer crashed" in first.unverified_reason
    assert second.verdict is Verdict.PASSED


def test_blocked_main_scenario_skips_the_remaining_scenarios(settings, site_url, tmp_path):
    llm = MockLLM(
        {
            "RawPlans": [plans("R1.C1", goals={"R1.C1": ["first", "second", "third"]})],
            "AgentDecision": [decision(ActionKind.DONE, completed=False, summary="Login wall")],
            "RawVerdict": [RawVerdict(verdict=Verdict.UNVERIFIED, unverified_reason="Blocked")],
        }
    )
    report, _ = run(settings, site_url, tmp_path, llm, spec_of(crit("R1.C1")))
    (v,) = report.verdicts
    assert v.verdict is Verdict.UNVERIFIED and len(v.scenarios) == 1
    assert sum(c.stage == "agent" for c in llm.calls) == 1


def test_resume_reuses_finished_verdicts_without_calling_the_model(settings, site_url, tmp_path):
    llm = MockLLM(
        {
            "RawPlans": [plans("R1.C1")],
            "AgentDecision": flow(),
            "RawVerdict": [verdict(Verdict.PASSED, observed_quote=MESSAGE)],
        }
    )
    first, _ = run(settings, site_url, tmp_path, llm, spec_of(crit("R1.C1")))
    again = MockLLM()
    second, _ = run(settings, site_url, tmp_path, again, spec_of(crit("R1.C1")), resume=True)
    assert again.calls == [] and second.verdicts == first.verdicts


def test_budget_stops_new_work_and_says_so(settings, site_url, tmp_path):
    settings.max_cost_usd = 0.0001  # the planning call alone costs more than this
    llm = MockLLM({"RawPlans": [plans("R1.C1", "R1.C2")]})
    report, _ = run(settings, site_url, tmp_path, llm, spec_of(crit("R1.C1"), crit("R1.C2")))
    assert [v.verdict for v in report.verdicts] == [Verdict.UNVERIFIED] * 2
    assert "budget" in report.verdicts[0].unverified_reason.lower()
    assert any("budget" in n.lower() for n in report.notes)
    assert all(c.stage == "plan" for c in llm.calls)


def test_no_criteria_selected_is_an_error(settings, site_url, tmp_path):
    with pytest.raises(ValueError, match="nothing to test"):
        run(settings, site_url, tmp_path, MockLLM(), spec_of(crit("R1.C1")), only=["R9"])


def test_select_criteria_filters_by_id_requirement_and_limit():
    spec = ParsedSpec(
        requirements=[
            Requirement(id="R1", title="a", criteria=[crit("R1.C1"), crit("R1.C2")]),
            Requirement(id="R2", title="b", criteria=[crit("R2.C1")]),
        ]
    )
    assert [c.id for c in select_criteria(spec, ["R2"], None)] == ["R2.C1"]
    assert [c.id for c in select_criteria(spec, ["R1.C2", "R2.C1"], None)] == ["R1.C2", "R2.C1"]
    assert [c.id for c in select_criteria(spec, None, 2)] == ["R1.C1", "R1.C2"]
