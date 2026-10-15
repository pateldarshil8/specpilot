import json

from typer.testing import CliRunner

from specpilot import llm as llm_pkg
from specpilot.cli import app
from specpilot.llm import LLMError, MockLLM
from specpilot.spec.parser import RawCriterion, RawRequirement, RawSpec

runner = CliRunner()

RAW = RawSpec(
    title="Demo",
    out_of_scope=["Signup"],
    requirements=[
        RawRequirement(
            title="Cart",
            criteria=[
                RawCriterion(
                    statement="Add an item",
                    expected_outcome="Cart shows 1 item",
                    source_excerpt="Users can add items to the cart",
                )
            ],
        )
    ],
)


def _spec_file(tmp_path):
    path = tmp_path / "prd.md"
    path.write_text("- Users can add items to the cart")
    return path


def test_version_flag():
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0 and "specpilot" in result.stdout


def test_parse_spec_json_output(tmp_path, monkeypatch):
    monkeypatch.setattr(llm_pkg, "create_llm", lambda settings: MockLLM({"RawSpec": [RAW]}))
    result = runner.invoke(app, ["parse-spec", str(_spec_file(tmp_path)), "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert data["requirements"][0]["criteria"][0]["id"] == "R1.C1"
    assert data["requirements"][0]["criteria"][0]["excerpt_verified"] is True
    assert data["out_of_scope"] == ["Signup"]


def test_parse_spec_pretty_output(tmp_path, monkeypatch):
    monkeypatch.setattr(llm_pkg, "create_llm", lambda settings: MockLLM({"RawSpec": [RAW]}))
    result = runner.invoke(app, ["parse-spec", str(_spec_file(tmp_path))])
    assert result.exit_code == 0
    assert "R1.C1" in result.stdout and "1 testable criteria" in result.stdout
    assert "Out of scope" in result.stdout


def test_parse_spec_reports_errors_without_a_traceback(tmp_path, monkeypatch):
    def boom(settings):
        raise LLMError("no key")

    monkeypatch.setattr(llm_pkg, "create_llm", boom)
    result = runner.invoke(app, ["parse-spec", str(_spec_file(tmp_path))])
    assert result.exit_code == 1 and "no key" in result.output
