"""``specpilot report``: re-render the report of a finished (or partial) run."""

from __future__ import annotations

from pathlib import Path

import typer

from specpilot.cli._common import console, err_console


def register(app: typer.Typer) -> None:
    @app.command("report")
    def report(
        run_dir: Path = typer.Argument(..., exists=True, file_okay=False, help="A run directory."),
    ) -> None:
        """Rebuild report.md / report.html from the saved report.json."""
        from specpilot.audit.store import RunStore
        from specpilot.report.render import write_all

        loaded = RunStore(run_dir).load_report()
        if loaded is None:
            err_console.print(f"[red]Error:[/red] no readable report.json in {run_dir}")
            raise typer.Exit(code=1)
        paths = write_all(loaded, run_dir)
        console.print(f"Wrote [cyan]{paths['html']}[/cyan] and [cyan]{paths['markdown']}[/cyan]")
