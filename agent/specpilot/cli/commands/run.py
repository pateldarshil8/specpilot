"""``specpilot run``: audit a live web application against its PRD, end to end."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import typer
from rich.table import Table

from specpilot import llm as llm_pkg
from specpilot.cli._common import console, err_console
from specpilot.config import Settings, get_settings
from specpilot.llm import LLMClient, LLMError
from specpilot.schemas import ParsedSpec, Verdict

_STYLE = {Verdict.PASSED: "green", Verdict.FAILED: "red", Verdict.UNVERIFIED: "yellow"}


def _load_spec(path: Path, client: LLMClient, settings: Settings) -> ParsedSpec:
    from specpilot.spec import SpecParser

    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        try:
            return ParsedSpec.model_validate_json(text)
        except ValueError:
            pass  # not a parsed spec; treat it as a PRD written as text
    return SpecParser(client, model=settings.model_for("spec")).parse(text)


def register(app: typer.Typer) -> None:
    @app.command("run")
    def run(
        url: str = typer.Argument(..., help="URL of the web application under test."),
        spec: Path = typer.Option(
            ...,
            "--spec",
            "-s",
            exists=True,
            dir_okay=False,
            help="PRD file (or parsed spec .json).",
        ),
        out: Path | None = typer.Option(None, "--out", "-o", help="Run directory."),
        only: str | None = typer.Option(
            None, "--only", help="Comma-separated criterion/requirement ids."
        ),
        limit: int | None = typer.Option(None, "--limit", help="Test only the first N criteria."),
        no_replay: bool = typer.Option(False, "--no-replay", help="Skip re-running failures."),
        resume: bool = typer.Option(False, "--resume", help="Continue a previous run in --out."),
        headed: bool = typer.Option(False, "--headed", help="Show the browser window."),
        max_cost: float | None = typer.Option(None, "--max-cost", help="Stop after this many USD."),
        provider: str | None = typer.Option(None, "--llm", help="LLM provider override."),
        fail_on_defects: bool = typer.Option(
            False, "--fail-on-defects", help="Exit 1 if any criterion failed."
        ),
    ) -> None:
        """Parse the PRD, plan scenarios, drive the browser, verify, and write the audit report."""
        from specpilot.audit import AuditRunner
        from specpilot.browser import BrowserError
        from specpilot.report.render import write_all

        settings = get_settings().model_copy()
        if provider:
            settings.llm_provider = provider
        if headed:
            settings.headless = False
        if no_replay:
            settings.replay_failures = False
        if max_cost is not None:
            settings.max_cost_usd = max_cost
        run_dir = out or Path(settings.data_dir) / "runs" / datetime.now().strftime("%Y%m%d-%H%M%S")

        try:
            client = llm_pkg.create_llm(settings)
            console.print("[bold]Reading the PRD...[/bold]")
            parsed = _load_spec(spec, client, settings)
            console.print(
                f"{len(parsed.all_criteria())} testable criteria in "
                f"{len(parsed.requirements)} requirements."
            )
            runner = AuditRunner(
                settings, client, run_dir, url, progress=console.print, resume=resume
            )
            report = runner.run(
                parsed,
                only=[s for s in (only or "").split(",") if s.strip()] or None,
                limit=limit,
            )
        except (LLMError, BrowserError, ValueError) as exc:
            err_console.print(f"[red]Error:[/red] {exc}")
            raise typer.Exit(code=1) from exc

        paths = write_all(report, run_dir)
        table = Table(title="Results")
        table.add_column("Criterion")
        table.add_column("Result")
        table.add_column("Summary")
        for v in report.verdicts:
            style = _STYLE[v.verdict]
            table.add_row(
                v.criterion_id,
                f"[{style}]{v.verdict.value}[/{style}]",
                (v.defect_title or v.unverified_reason or v.observed)[:90],
            )
        console.print(table)
        cost = report.cost.total_usd
        console.print(
            f"[green]{report.count(Verdict.PASSED)} passed[/green], "
            f"[red]{report.count(Verdict.FAILED)} failed[/red], "
            f"[yellow]{report.count(Verdict.UNVERIFIED)} unverified[/yellow]. "
            f"Estimated cost: {'n/a' if cost is None else f'{cost:.4f} USD'}"
        )
        console.print(f"Report: [cyan]{paths['html']}[/cyan]  (also report.md, report.json)")
        if fail_on_defects and report.count(Verdict.FAILED):
            raise typer.Exit(code=1)
