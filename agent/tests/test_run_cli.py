import json

from factories import criterion
from helpers import decision, ref_in
from typer.testing import CliRunner

from specpilot import llm as llm_pkg
from specpilot.cli import app
from specpilot.llm import LLMError, MockLLM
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


def spec_file(tmp_path):
    c = criterion(
        id="R1.C1", requirement_id="R1", statement="Rejects zero", expected_outcome=MESSAGE
    )
    spec = ParsedSpec(
        title="Fixture Shop", requirements=[Requirement(id="R1", title="Cart", criteria=[c])]
    )
    path = tmp_path / "spec.json"
    path.write_text(spec.model_dump_json())
    return path


def scripted_llm():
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


def test_run_writes_the_full_report_and_report_command_rerenders_it(
    site_url, tmp_path, monkeypatch, settings
):
    monkeypatch.setattr(llm_pkg, "create_llm", lambda s: scripted_llm())
    monkeypatch.setenv("SPECPILOT_MAX_STEPS_PER_CRITERION", "8")
    if settings.browser_executable_path:
        monkeypatch.setenv("SPECPILOT_BROWSER_EXECUTABLE_PATH", settings.browser_executable_path)
        monkeypatch.setenv("SPECPILOT_BROWSER_ARGS", settings.browser_args)
    from specpilot.config import get_settings

    get_settings.cache_clear()
    out = tmp_path / "out"
    result = CliRunner().invoke(
        app, ["run", site_url, "--spec", str(spec_file(tmp_path)), "--out", str(out)]
    )
    assert result.exit_code == 0, result.output
    assert "1 passed" in result.stdout and "report.html" in result.stdout
    data = json.loads((out / "report.json").read_text())
    assert (
        data["verdicts"][0]["verdict"] == "passed" and data["cost"]["total_calls"] == 6
    )  # plan + 4 agent + verify
    assert (out / "report.md").exists() and (out / "report.html").exists()

    (out / "report.html").unlink()
    again = CliRunner().invoke(app, ["report", str(out)])
    assert again.exit_code == 0 and (out / "report.html").exists()


def test_fail_on_defects_sets_the_exit_code(site_url, tmp_path, monkeypatch, settings):
    llm = scripted_llm()
    llm.responses["RawVerdict"] = [
        RawVerdict(verdict=Verdict.FAILED, expected="e", observed="o", observed_quote=MESSAGE),
        RawVerdict(verdict=Verdict.FAILED, expected="e", observed="o", observed_quote=MESSAGE),
    ]
    llm.responses["AgentDecision"] = llm.responses["AgentDecision"] * 2
    monkeypatch.setattr(llm_pkg, "create_llm", lambda s: llm)
    from specpilot.config import get_settings

    get_settings.cache_clear()
    args = ["run", site_url, "--spec", str(spec_file(tmp_path)), "--out", str(tmp_path / "o2")]
    assert CliRunner().invoke(app, [*args, "--fail-on-defects"]).exit_code == 1


def test_errors_are_reported_without_a_traceback(tmp_path, monkeypatch):
    def boom(settings):
        raise LLMError("no key")

    monkeypatch.setattr(llm_pkg, "create_llm", boom)
    result = CliRunner().invoke(app, ["run", "http://x", "--spec", str(spec_file(tmp_path))])
    assert result.exit_code == 1 and "no key" in result.output


def test_report_command_without_a_report(tmp_path):
    result = CliRunner().invoke(app, ["report", str(tmp_path)])
    assert result.exit_code == 1 and "no readable report.json" in result.output
