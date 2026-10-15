"""Command line interface.

Commands live in ``specpilot/cli/commands/``; every module there exposes
``register(app)`` and is discovered automatically.
"""

from __future__ import annotations

import importlib
import pkgutil

import typer

from specpilot import __version__

app = typer.Typer(
    name="specpilot",
    help="SpecPilot: test a live web app against its product requirements.",
    no_args_is_help=True,
    add_completion=False,
)


def _show_version(value: bool) -> None:
    if value:
        typer.echo(f"specpilot {__version__}")
        raise typer.Exit()


@app.callback()
def _root(
    version: bool = typer.Option(
        False,
        "--version",
        callback=_show_version,
        is_eager=True,
        help="Show the version and exit.",
    ),
) -> None:
    """SpecPilot command line."""


def _register_commands() -> None:
    from specpilot.cli import commands

    for module in pkgutil.iter_modules(commands.__path__):
        importlib.import_module(f"{commands.__name__}.{module.name}").register(app)


_register_commands()

__all__ = ["app"]
