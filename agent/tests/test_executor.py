from helpers import decision, ref_in

from specpilot.agent import EvidenceWriter, Executor
from specpilot.llm import MockLLM
from specpilot.schemas import ActionKind, ExecutionTask, FinishReason


def task(**kw):
    base = dict(
        criterion_id="T1",
        statement="Quantity below 1 is rejected",
        expected_outcome="Validation message shown",
        goal="Try quantity 0",
        max_steps=8,
    )
    return ExecutionTask(**{**base, **kw})


def scripted(session, settings, tmp_path, script, **kw):
    """Run the executor with a scripted LLM. ``script`` items may be callables(observation text)."""
    llm = MockLLM({"AgentDecision": script})
    evidence = EvidenceWriter(tmp_path / "run")
    steps = []
    result = Executor(llm, session, settings, evidence=evidence, on_step=steps.append).run(
        task(**kw)
    )
    return result, llm, evidence, steps


def test_full_run_records_steps_and_evidence(session, settings, tmp_path):
    def first(system, user, images, schema):
        return decision(ActionKind.TYPE, ref=ref_in(user, "Quantity"), value="0")

    def second(system, user, images, schema):
        return decision(ActionKind.CLICK, ref=ref_in(user, "Add to cart"))

    script = [
        first,
        second,
        decision(ActionKind.ASSERT_TEXT, value="Quantity must be at least 1"),
        decision(ActionKind.DONE, completed=True, summary="Validation message appeared."),
    ]
    result, llm, evidence, steps = scripted(session, settings, tmp_path, script)

    assert result.finished_reason is FinishReason.DONE and result.completed is True
    assert [s.action.kind for s in result.steps][-2:] == [ActionKind.ASSERT_TEXT, ActionKind.DONE]
    assert result.steps[2].result.assertion is True
    assert len(steps) == 4  # on_step fired for every step
    saved = evidence.read_result("T1")
    assert saved.summary == "Validation message appeared."
    run = tmp_path / "run" / "T1"
    assert len((run / "steps.jsonl").read_text().splitlines()) == 4
    assert (tmp_path / "evidence" / "T1" / "step-001.jpg").exists()
    assert {c.stage for c in llm.calls} == {"agent"}


def test_agent_can_report_that_it_could_not_complete(session, settings, tmp_path):
    script = [decision(ActionKind.DONE, completed=False, summary="No such feature.")]
    result, *_ = scripted(session, settings, tmp_path, script)
    assert result.finished_reason is FinishReason.DONE and result.completed is False


def test_step_budget_is_enforced(session, settings, tmp_path):
    script = [decision(ActionKind.SCROLL, value="down")] * 2 + [decision(ActionKind.WAIT, ms=1)] * 5
    result, *_ = scripted(session, settings, tmp_path, script, max_steps=3)
    assert result.finished_reason is FinishReason.MAX_STEPS and len(result.steps) == 3


def test_repetition_triggers_a_hint_and_then_stops(session, settings, tmp_path):
    seen = []

    def spy(system, user, images, schema):
        seen.append(user)
        return decision(ActionKind.WAIT, ms=1)

    result, *_ = scripted(session, settings, tmp_path, [spy] * 10, max_steps=10)
    assert result.finished_reason is FinishReason.LOOP
    assert any("repeating the same action" in u for u in seen)


def test_repeated_failures_abort_the_run(session, settings, tmp_path):
    script = [decision(ActionKind.CLICK, ref=f"e{900 + i}") for i in range(10)]
    result, *_ = scripted(session, settings, tmp_path, script, max_steps=10)
    assert result.finished_reason is FinishReason.ERROR and "in a row failed" in result.error


def test_blocked_navigation_is_surfaced_in_the_result(session, settings, tmp_path):
    script = [
        decision(ActionKind.NAVIGATE, value="http://outside.invalid/"),
        decision(ActionKind.DONE, completed=False, summary="could not leave"),
    ]
    result, *_ = scripted(session, settings, tmp_path, script)
    assert result.blocked_navigations == ["http://outside.invalid/"]
    assert not result.steps[0].result.ok


def test_llm_failure_ends_the_run_gracefully(session, settings, tmp_path):
    result, *_ = scripted(session, settings, tmp_path, [])
    assert result.finished_reason is FinishReason.ERROR and result.error


def test_timeout_budget(session, settings, tmp_path):
    settings.criterion_timeout_s = -1
    result, *_ = scripted(session, settings, tmp_path, [decision(ActionKind.WAIT, ms=1)])
    assert result.finished_reason is FinishReason.TIMEOUT


def test_vision_flag_controls_whether_screenshots_are_sent(session, settings, tmp_path):
    settings.use_vision = False
    _, llm, *_ = scripted(session, settings, tmp_path, [decision(ActionKind.DONE, summary="x")])
    assert llm.calls[0].images == 0
    settings.use_vision = True
    _, llm, *_ = scripted(session, settings, tmp_path, [decision(ActionKind.DONE, summary="x")])
    assert llm.calls[0].images == 1
