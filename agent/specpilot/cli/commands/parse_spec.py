"""``specpilot parse-spec``: show how a PRD is understood."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.table import Table

from specpilot import llm as llm_pkg
from specpilot.cli._common import console, err_console
from specpilot.config import get_settings
from specpilot.llm import LLMError
from specpilot.spec import SpecParseError, SpecParser


def register(app: typer.Typer) -> None:
    @app.command("parse-spec")
    def parse_spec(
        spec_file: Path = typer.Argument(
            ..., exists=True, dir_okay=False, readable=True, help="PRD file (md, txt, ...)."
        ),
        as_json: bool = typer.Option(False, "--json", help="Print machine-readable JSON."),
        provider: str | None = typer.Option(None, "--llm", help="LLM provider override."),
    ) -> None:
        """Turn a PRD into structured, testable, traceable requirements."""
        settings = get_settings().model_copy()
        if provider:
            settings.llm_provider = provider
        try:
            client = llm_pkg.create_llm(settings)
            spec = SpecParser(client, model=settings.model_for("spec")).parse(
                spec_file.read_text(encoding="utf-8")
            )
        except (LLMError, SpecParseError) as exc:
            err_console.print(f"[red]Error:[/red] {exc}")
            raise typer.Exit(code=1) from exc

        if as_json:
            typer.echo(spec.model_dump_json(indent=2))
            return

        console.print(f"[bold]{spec.title}[/bold]  [dim]({spec.source_format})[/dim]")
        if spec.summary:
            console.print(spec.summary)
        for req in spec.requirements:
            table = Table(title=f"{req.id}  {req.title}  [{req.priority.value}]", show_lines=True)
            table.add_column("ID", no_wrap=True)
            table.add_column("Criterion")
            table.add_column("Expected outcome")
            table.add_column("Priority", no_wrap=True)
            for c in req.criteria:
                flag = "" if c.excerpt_verified else " [yellow](excerpt not found in PRD)[/yellow]"
                table.add_row(c.id, c.statement + flag, c.expected_outcome, c.priority.value)
            console.print(table)
        if spec.out_of_scope:
            console.print(
                "[dim]Out of scope (not tested): " + "; ".join(spec.out_of_scope) + "[/dim]"
            )
        unverified = sum(1 for c in spec.all_criteria() if not c.excerpt_verified)
        console.print(f"[green]{len(spec.all_criteria())} testable criteria extracted.[/green]")
        if unverified:
            console.print(
                f"[yellow]{unverified} criteria cite wording not found in the PRD.[/yellow]"
            )
