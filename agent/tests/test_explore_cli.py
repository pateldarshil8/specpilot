from helpers import decision
from typer.testing import CliRunner

from specpilot import llm as llm_pkg
from specpilot.cli import app
from specpilot.llm import MockLLM
from specpilot.schemas import ActionKind


def test_explore_runs_the_agent_and_writes_evidence(site_url, tmp_path, monkeypatch, settings):
    script = [
        decision(ActionKind.ASSERT_TEXT, value="Fixture Shop"),
        decision(ActionKind.DONE, completed=True, summary="Home page loads."),
    ]
    monkeypatch.setattr(llm_pkg, "create_llm", lambda s: MockLLM({"AgentDecision": script}))
    if settings.browser_executable_path:
        monkeypatch.setenv("SPECPILOT_BROWSER_EXECUTABLE_PATH", settings.browser_executable_path)
    out = tmp_path / "ev"
    result = CliRunner().invoke(
        app, ["explore", site_url, "--goal", "Open the home page", "--out", str(out)]
    )
    assert result.exit_code == 0, result.output
    assert "Home page loads." in result.stdout and "done" in result.stdout
    assert (out / "explore" / "result.json").exists()
