"""Agent notes, the resize/double-click actions, state-changing ordering and the reset hook."""

import sys

from helpers import decision, find
from test_audit_runner import MESSAGE, crit, flow, spec_of, verdict
from test_executor import scripted  # noqa: I001

from specpilot.agent.executor import MAX_NOTES_TOTAL, _remember
from specpilot.audit import AuditRunner
from specpilot.browser import execute_action
from specpilot.llm import MockLLM
from specpilot.plan.planner import RawPlans
from specpilot.schemas import (
    Action,
    ActionKind,
    CriterionPlan,
    Scenario,
    Verdict,
)


def act(session, kind, **kw):
    return execute_action(session, Action(kind=kind, **kw))


def test_resize_changes_the_viewport_and_rejects_bad_input(session):
    session.observe(0)
    assert act(session, ActionKind.RESIZE, value="480x800").ok
    assert session.page.viewport_size == {"width": 480, "height": 800}
    for bad in ("wide", "480", "10x10", "99999x99999", None):
        assert not act(session, ActionKind.RESIZE, value=bad).ok


def test_double_click_acts_on_an_element(session):
    obs = session.observe(0)
    assert act(session, ActionKind.DOUBLE_CLICK, ref=find(obs, "Add to cart")).ok
    assert not act(session, ActionKind.DOUBLE_CLICK, ref="e9999").ok


def test_notes_are_remembered_across_pages(session, settings, tmp_path):
    seen = {}

    def second(system, user, images, schema):
        seen["prompt"] = user
        return decision(ActionKind.DONE, completed=True, summary="ok")

    first = {
        **decision(ActionKind.NAVIGATE, value="/about.html"),
        "notes": "Dashboard balance is $4,369.75",
    }
    result, *_ = scripted(session, settings, tmp_path, [first, second])
    assert result.completed is True
    assert "Your notes so far" in seen["prompt"]
    assert "Dashboard balance is $4,369.75" in seen["prompt"]


def test_notes_are_deduplicated_and_bounded():
    notes: list[str] = []
    _remember(notes, "a   fact")
    _remember(notes, "a fact")
    _remember(notes, "  ")
    assert notes == ["a fact"]
    for i in range(40):
        _remember(notes, f"{i} " + "x" * 300)
    assert sum(len(n) for n in notes) <= MAX_NOTES_TOTAL and notes[-1].startswith("39 ")


def _two_criterion_run(settings, site_url, tmp_path, *, reset=None):
    settings.max_steps_per_criterion = 8
    if reset:
        settings.reset_command = reset
    mutating = CriterionPlan(
        criterion_id="R1.C1", scenarios=[Scenario(goal="Submit it", changes_data=True)]
    )
    read_only = CriterionPlan(criterion_id="R1.C2", scenarios=[Scenario(goal="Look at it")])
    llm = MockLLM(
        {
            "RawPlans": [RawPlans(plans=[mutating, read_only])],
            "AgentDecision": flow() + flow(),
            "RawVerdict": [verdict(Verdict.PASSED, observed_quote=MESSAGE)] * 2,
        }
    )
    lines: list[str] = []
    runner = AuditRunner(settings, llm, tmp_path / "run", site_url, progress=lines.append)
    report = runner.run(spec_of(crit("R1.C1"), crit("R1.C2")))
    return report, lines


def test_state_changing_checks_run_last_but_report_in_spec_order(settings, site_url, tmp_path):
    report, lines = _two_criterion_run(settings, site_url, tmp_path)
    started = [ln for ln in lines if ln.startswith("[")]
    assert started[0].startswith("[1/2] R1.C2") and started[1].startswith("[2/2] R1.C1")
    assert [v.criterion_id for v in report.verdicts] == ["R1.C1", "R1.C2"]


def test_reset_command_runs_before_every_scenario(settings, site_url, tmp_path):
    marker = tmp_path / "resets.txt"
    script = tmp_path / "reset.py"
    script.write_text(f"open({str(marker)!r}, 'a').write('x')\n")
    _two_criterion_run(settings, site_url, tmp_path, reset=f"{sys.executable} {script}")
    assert marker.read_text() == "xx"


def test_a_broken_reset_command_warns_once_and_the_audit_continues(settings, site_url, tmp_path):
    report, lines = _two_criterion_run(
        settings, site_url, tmp_path, reset="/nonexistent/reset-command"
    )
    assert len(report.verdicts) == 2
    assert sum("reset command failed" in ln for ln in lines) == 1
