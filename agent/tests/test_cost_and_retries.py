from test_security import make_report
from typer.testing import CliRunner

from specpilot.audit.store import RunStore
from specpilot.cli import app
from specpilot.config import Settings
from specpilot.llm import create_llm
from specpilot.llm.anthropic_client import AnthropicClient
from specpilot.report.cost_export import to_csv, to_markdown
from specpilot.schemas import CostRow, CostSummary


def cost() -> CostSummary:
    rows = [
        CostRow(
            stage="agent",
            model="m1",
            calls=4,
            input_tokens=4000,
            output_tokens=400,
            cache_read_tokens=1000,
            cache_write_tokens=200,
            usd=0.0123,
        ),
        CostRow(
            stage="verify",
            model="mystery",
            calls=1,
            input_tokens=900,
            output_tokens=90,
            cache_read_tokens=0,
            cache_write_tokens=0,
            usd=None,
        ),
    ]
    return CostSummary(
        rows=rows,
        total_usd=0.0123,
        total_calls=5,
        total_input_tokens=4900,
        total_output_tokens=490,
        unpriced_models=["mystery"],
        per_criterion_usd=0.0123,
    )


def test_csv_lists_every_row_and_a_total():
    lines = to_csv(cost()).splitlines()
    assert lines[0].startswith("stage,model,calls")
    assert lines[1] == "agent,m1,4,4000,400,1000,200,0.012300"
    assert lines[2].endswith(",")  # unpriced model has an empty USD cell
    assert lines[-1] == "total,,5,4900,490,1000,200,0.012300"


def test_markdown_table_notes_unpriced_models():
    text = to_markdown(cost())
    assert "| agent | m1 | 4 |" in text and "**$0.0123**" in text
    assert "No price known for: mystery" in text and "per criterion" in text


def test_cost_command_prints_exports_and_reports_errors(tmp_path):
    report = make_report("fine")
    report.cost = cost()
    RunStore(tmp_path).save_report(report)
    runner = CliRunner()

    table = runner.invoke(app, ["cost", str(tmp_path)])
    assert table.exit_code == 0 and "Total" in table.stdout and "m1" in table.stdout

    csv_out = runner.invoke(app, ["cost", str(tmp_path), "--format", "csv"])
    assert csv_out.exit_code == 0 and csv_out.stdout.startswith("stage,model")

    target = tmp_path / "cost.md"
    md = runner.invoke(app, ["cost", str(tmp_path), "-f", "markdown", "-o", str(target)])
    assert md.exit_code == 0 and "| agent |" in target.read_text()

    assert runner.invoke(app, ["cost", str(tmp_path), "-f", "xml"]).exit_code == 2
    empty = tmp_path / "empty"
    empty.mkdir()
    missing = runner.invoke(app, ["cost", str(empty)])
    assert missing.exit_code == 1 and "no readable report.json" in missing.output


def test_retry_and_timeout_settings_reach_the_sdk(monkeypatch):
    seen: dict = {}

    class FakeAnthropic:
        def __init__(self, **kwargs):
            seen.update(kwargs)

    monkeypatch.setattr("anthropic.Anthropic", FakeAnthropic)
    AnthropicClient(api_key="k", model="m", max_retries=7, timeout_s=33.0)
    assert seen == {"api_key": "k", "max_retries": 7, "timeout": 33.0}

    seen.clear()
    settings = Settings(
        _env_file=None,
        llm_provider="anthropic",
        anthropic_api_key="k2",
        llm_max_retries=5,
        llm_timeout_s=45.0,
    )
    create_llm(settings)
    assert seen == {"api_key": "k2", "max_retries": 5, "timeout": 45.0}
