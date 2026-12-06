"""Typer CLI. Thin wrapper over dodsm.services."""

import threading
import webbrowser
from pathlib import Path
from typing import Annotated

import typer
import uvicorn

from dodsm import __version__
from dodsm.app import create_app
from dodsm.services.install import install_server
from dodsm.services.srcds64 import ensure_srcds_win64
from dodsm.services.steamcmd import InstallError

app = typer.Typer(
    help="Install and manage Day of Defeat: Source dedicated servers.", no_args_is_help=True
)


@app.command()
def version() -> None:
    """Show the version."""
    typer.echo(__version__)


@app.command()
def install(
    dir: Annotated[Path, typer.Option("--dir", help="Folder to install the server into.")],
) -> None:
    """Download SteamCMD and install/update/validate the DoD:S server (profiles come in B2)."""
    try:
        install_server(dir, progress=typer.echo)
        ensure_srcds_win64(
            dir,
            progress=typer.echo,
            confirm_download=lambda msg: typer.confirm(f"{msg}\nDownload now?"),
        )
    except InstallError as e:
        typer.secho(str(e), fg=typer.colors.RED, err=True)
        raise typer.Exit(1) from e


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
