"""``specpilot serve``: start the API and the dashboard."""

from __future__ import annotations

import typer

from specpilot.cli._common import console
from specpilot.config import get_settings

_LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def register(app: typer.Typer) -> None:
    @app.command("serve")
    def serve(
        host: str | None = typer.Option(None, "--host", help="Interface to bind."),
        port: int | None = typer.Option(None, "--port", help="Port to listen on."),
    ) -> None:
        """Serve the run API and the dashboard (http://127.0.0.1:8000 by default)."""
        import uvicorn

        from specpilot.api import create_app

        settings = get_settings()
        bind = host or settings.web_host
        number = port or settings.web_port
        if bind not in _LOOPBACK:
            console.print(
                "[yellow]Warning:[/yellow] the API has no authentication. Only expose it on a "
                "trusted network or behind your own proxy."
            )
        console.print(f"SpecPilot dashboard: [cyan]http://{bind}:{number}[/cyan]")
        uvicorn.run(create_app(settings), host=bind, port=number, log_level="warning")
