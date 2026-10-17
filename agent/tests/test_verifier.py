import pytest
from factories import criterion, result, scenario, step

from specpilot.llm import MockLLM
from specpilot.schemas import (
    ActionKind,
    FinishReason,
    Priority,
    ScenarioKind,
    Severity,
    Verdict,
)
from specpilot.verify import Verifier
from specpilot.verify.verifier import RawVerdict


def verify(raw: RawVerdict, results=None, crit=None, scenarios=None):
    llm = MockLLM({"RawVerdict": [raw]})
    results = results or [result()]
    scenarios = scenarios or [scenario() for _ in results]
    verdict = Verifier(llm, model="v").verify(
        crit or criterion(), list(zip(scenarios, results, strict=True))
    )
    return verdict, llm


def raw(verdict, **kw):
    return RawVerdict(verdict=verdict, expected="e", observed="o", **kw)


def test_failed_with_a_quote_found_in_the_evidence_is_kept():
    v, llm = verify(
        raw(Verdict.FAILED, observed_quote="quantity must be AT LEAST 1", defect_title="Wrong text")
    )
    assert v.verdict is Verdict.FAILED and v.quote_grounded
    assert v.severity is Severity.HIGH  # defaults from the HIGH priority criterion
    assert v.defect_title == "Wrong text"
    assert v.repro_steps[0].startswith("Open http://app.test/")
    assert 'Click button "Add to cart".' in v.repro_steps
    assert (llm.calls[0].stage, llm.calls[0].model) == ("verify", "v")


def test_invented_quote_downgrades_to_unverified():
    v, _ = verify(raw(Verdict.FAILED, observed_quote="Error 500: server exploded"))
    assert v.verdict is Verdict.UNVERIFIED and not v.quote_grounded
    assert "not found" in v.unverified_reason and v.notes


def test_verdict_without_any_quote_needs_a_matching_assertion():
    with_assert = result(
        steps=[step(1, ActionKind.ASSERT_TEXT, value="Quantity must be at least 1", assertion=True)]
    )
    v, _ = verify(raw(Verdict.PASSED), [with_assert])
    assert v.verdict is Verdict.PASSED

    wrong_polarity = result(
        steps=[
            step(1, ActionKind.ASSERT_TEXT, value="Quantity must be at least 1", assertion=False)
        ]
    )
    v, _ = verify(raw(Verdict.PASSED), [wrong_polarity])
    assert v.verdict is Verdict.UNVERIFIED

    v, _ = verify(raw(Verdict.FAILED), [wrong_polarity])
    assert v.verdict is Verdict.FAILED  # an explicit failed assertion backs a failure


def test_quote_matching_ignores_case_whitespace_and_curly_quotes():
    r = result(text="You can’t   transfer more than the balance")
    v, _ = verify(
        raw(Verdict.PASSED, observed_quote="you can't transfer more than the BALANCE"), [r]
    )
    assert v.verdict is Verdict.PASSED and v.quote_grounded


def test_nothing_observed_means_no_model_call_and_unverified():
    empty = result(
        text="", steps=[], completed=None, finished=FinishReason.ERROR, error="browser died"
    )
    v, llm = verify(raw(Verdict.PASSED), [empty])
    assert llm.calls == []
    assert v.verdict is Verdict.UNVERIFIED and "browser died" in v.unverified_reason


def test_pass_requires_the_main_scenario_to_be_completed():
    blocked = result(completed=False)
    v, _ = verify(raw(Verdict.PASSED, observed_quote="Quantity must be at least 1"), [blocked])
    assert v.verdict is Verdict.UNVERIFIED and "main scenario" in v.unverified_reason

    looped = result(finished=FinishReason.LOOP, completed=None)
    v, _ = verify(raw(Verdict.PASSED, observed_quote="Quantity must be at least 1"), [looped])
    assert v.verdict is Verdict.UNVERIFIED


def test_limited_verifiability_is_never_reported_as_a_pass():
    crit = criterion(verifiability="limited", verifiability_note="Server-side calls are invisible")
    v, _ = verify(raw(Verdict.PASSED, observed_quote="Quantity must be at least 1"), crit=crit)
    assert v.verdict is Verdict.UNVERIFIED
    assert "Server-side calls are invisible" in v.unverified_reason
    v, _ = verify(raw(Verdict.FAILED, observed_quote="Quantity must be at least 1"), crit=crit)
    assert v.verdict is Verdict.FAILED  # a visible violation is still a failure


def test_unverified_passes_through_with_its_reason():
    v, _ = verify(raw(Verdict.UNVERIFIED, unverified_reason="Login wall blocked the flow"))
    assert v.verdict is Verdict.UNVERIFIED and v.unverified_reason == "Login wall blocked the flow"
    assert v.severity is None


def test_deciding_scenario_picks_the_repro_steps_and_severity_override():
    neg = result(
        cid="R1.C1-s2",
        steps=[step(1, ActionKind.CLICK, target='button "Negative path"', ref="e1")],
    )
    pairs_results = [result(), neg]
    kinds = [scenario(ScenarioKind.NORMAL), scenario(ScenarioKind.NEGATIVE)]
    v, _ = verify(
        raw(
            Verdict.FAILED,
            observed_quote="Quantity must be at least 1",
            deciding_scenario=2,
            severity=Severity.CRITICAL,
        ),
        pairs_results,
        scenarios=kinds,
    )
    assert v.severity is Severity.CRITICAL
    assert 'Click button "Negative path".' in v.repro_steps
    assert len(v.scenarios) == 2 and v.scenarios[1].kind is ScenarioKind.NEGATIVE


@pytest.mark.parametrize(
    ("priority", "severity"),
    [
        (Priority.HIGH, Severity.HIGH),
        (Priority.MEDIUM, Severity.MEDIUM),
        (Priority.LOW, Severity.LOW),
    ],
)
def test_default_severity_follows_priority(priority, severity):
    v, _ = verify(
        raw(Verdict.FAILED, observed_quote="Quantity must be at least 1"),
        crit=criterion(priority=priority),
    )
    assert v.severity is severity


def test_console_errors_and_failed_requests_are_collected():
    r = result()
    r.console_errors = ["boom"]
    r.failed_requests = ["HTTP 500 POST /api/x"]
    v, _ = verify(raw(Verdict.FAILED, observed_quote="Quantity must be at least 1"), [r])
    assert v.console_errors == ["boom"] and v.failed_requests == ["HTTP 500 POST /api/x"]


def test_screenshots_are_sent_to_the_verifier_when_available():
    r = result()
    r.final_screenshot = "R1.C1-s1/step-002.jpg"
    llm = MockLLM({"RawVerdict": [raw(Verdict.UNVERIFIED, unverified_reason="x")]})
    Verifier(llm, images=2, read_image=lambda rel: b"JPEG").verify(criterion(), [(scenario(), r)])
    assert llm.calls[0].images == 1
    llm = MockLLM({"RawVerdict": [raw(Verdict.UNVERIFIED, unverified_reason="x")]})
    Verifier(llm, images=0, read_image=lambda rel: b"JPEG").verify(criterion(), [(scenario(), r)])
    assert llm.calls[0].images == 0
