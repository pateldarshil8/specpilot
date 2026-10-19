"""``specpilot cost``: show or export the cost breakdown of a finished run."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.table import Table

from specpilot.audit.store import RunStore
from specpilot.cli._common import console, err_console
from specpilot.report.cost_export import to_csv, to_markdown


def register(app: typer.Typer) -> None:
    @app.command("cost")
    def cost(
        run_dir: Path = typer.Argument(..., exists=True, file_okay=False, help="Run directory."),
        fmt: str = typer.Option("table", "--format", "-f", help="table, csv or markdown."),
        out: Path | None = typer.Option(None, "--out", "-o", help="Write to this file."),
    ) -> None:
        """Print what a run cost, by stage and model."""
        report = RunStore(run_dir).load_report()
        if report is None:
            err_console.print(f"[red]Error:[/red] no readable report.json in {run_dir}")
            raise typer.Exit(code=1)
        summary = report.cost
        fmt = fmt.lower()
        if fmt in ("csv", "markdown", "md"):
            text = to_csv(summary) if fmt == "csv" else to_markdown(summary)
            if out:
                out.write_text(text, encoding="utf-8")
                console.print(f"Wrote {out}")
            else:
                typer.echo(text, nl=False)
            return
        if fmt != "table":
            err_console.print(f"[red]Error:[/red] unknown format {fmt!r}")
            raise typer.Exit(code=2)
        table = Table(title="Cost by stage and model")
        for column in ("Stage", "Model", "Calls", "Input", "Output", "Cache read", "USD"):
            table.add_column(column, justify="left" if column in ("Stage", "Model") else "right")
        for r in summary.rows:
            table.add_row(
                r.stage,
                r.model,
                str(r.calls),
                f"{r.input_tokens:,}",
                f"{r.output_tokens:,}",
                f"{r.cache_read_tokens:,}",
                "n/a" if r.usd is None else f"{r.usd:.4f}",
            )
        total = "n/a" if summary.total_usd is None else f"{summary.total_usd:.4f}"
        table.add_row("Total", "", str(summary.total_calls), "", "", "", total, style="bold")
        console.print(table)
