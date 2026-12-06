"""Typer CLI. Thin wrapper over dodsm.services."""

import threading
import webbrowser

import typer
import uvicorn

from dodsm import __version__
from dodsm.app import create_app

app = typer.Typer(
    help="Install and manage Day of Defeat: Source dedicated servers.", no_args_is_help=True
)


@app.command()
def version() -> None:
    """Show the version."""
    typer.echo(__version__)


@app.command()
def ui(
    port: int = typer.Option(8765, help="Port for the local web UI."),
    no_browser: bool = typer.Option(False, "--no-browser", help="Do not open the browser."),
) -> None:
    """Start the web UI (127.0.0.1 only) and open it in the browser."""
    url = f"http://127.0.0.1:{port}/"
    if not no_browser:
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()
    typer.echo(f"DoD:S Server Manager running at {url} (Ctrl+C to stop)")
    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_level="warning")
