"""``specpilot explore``: let the agent pursue an ad-hoc goal on a live page."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import typer
from rich.table import Table

from specpilot import llm as llm_pkg
from specpilot.cli._common import console, err_console
from specpilot.config import get_settings
from specpilot.llm import LLMError


def register(app: typer.Typer) -> None:
    @app.command("explore")
    def explore(
        url: str = typer.Argument(..., help="URL of the web application."),
        goal: str = typer.Option(..., "--goal", "-g", help="What the agent should try to do."),
        max_steps: int | None = typer.Option(None, "--max-steps", help="Action budget."),
        headed: bool = typer.Option(False, "--headed", help="Show the browser window."),
        out: Path | None = typer.Option(None, "--out", help="Evidence directory."),
        provider: str | None = typer.Option(None, "--llm", help="LLM provider override."),
    ) -> None:
        """Run the browser agent on URL with a free-form goal and print what it did."""
        from specpilot.agent import EvidenceWriter, Executor
        from specpilot.browser import BrowserError, BrowserSession
        from specpilot.schemas import ExecutionTask

        settings = get_settings().model_copy()
        if provider:
            settings.llm_provider = provider
        if headed:
            settings.headless = False
        budget = max_steps or settings.max_steps_per_criterion
        run_dir = out or Path(settings.data_dir) / "explore" / datetime.now().strftime(
            "%Y%m%d-%H%M%S"
        )

        try:
            client = llm_pkg.create_llm(settings)
            task = ExecutionTask(
                criterion_id="explore",
                statement=goal,
                expected_outcome="Report exactly what you observe.",
                goal=goal,
                max_steps=budget,
            )
            with BrowserSession(settings, url, evidence_root=run_dir) as session:
                result = Executor(
                    client,
                    session,
                    settings,
                    evidence=EvidenceWriter(run_dir),
                    on_step=lambda s: console.print(f"[dim]{s.index:>2}.[/dim] {s.action.short()}"),
                ).run(task)
        except (LLMError, BrowserError) as exc:
            err_console.print(f"[red]Error:[/red] {exc}")
            raise typer.Exit(code=1) from exc

        table = Table(title=f"Explore: {goal}")
        table.add_column("#", justify="right")
        table.add_column("Action")
        table.add_column("Result")
        for s in result.steps:
            table.add_row(str(s.index), s.action.short(), s.result.message)
        console.print(table)
        console.print(f"[bold]Finished:[/bold] {result.finished_reason.value}")
        if result.summary:
            console.print(f"[bold]Agent summary:[/bold] {result.summary}")
        if result.error:
            console.print(f"[yellow]Note:[/yellow] {result.error}")
        console.print(f"Evidence saved to [cyan]{run_dir}[/cyan]")
