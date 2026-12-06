"""Typer CLI. Thin wrapper over dodsm.services."""

import threading
import webbrowser
from pathlib import Path
from typing import Annotated

import typer
import uvicorn

from dodsm import __version__
from dodsm.app import create_app
from dodsm.services.config import launch_command, write_config
from dodsm.services.install import install_server
from dodsm.services.process import ProcessError, ProcessManager, SupervisorThread
from dodsm.services.profiles import (
    Profile,
    ProfileError,
    ProfileStore,
    get_rcon_password,
)
from dodsm.services.rcon import RconError, run_command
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


profile_app = typer.Typer(help="Create and manage server profiles.", no_args_is_help=True)
app.add_typer(profile_app, name="profile")

_INT_KEYS = {"game_port", "max_players"}
_LIST_KEYS = {"mapcycle"}


def _fail(e: Exception) -> typer.Exit:
    typer.secho(str(e), fg=typer.colors.RED, err=True)
    return typer.Exit(1)


@profile_app.command("list")
def profile_list() -> None:
    """List profiles."""
    for name in ProfileStore().list():
        typer.echo(name)


@profile_app.command("create")
def profile_create(
    name: str,
    dir: Annotated[Path, typer.Option("--dir", help="Server install folder.")],
    port: int = 27015,
    max_players: int = 24,
    start_map: str = "dod_avalanche",
    hostname: str = "DoD:S Server",
    lan_only: bool = True,
) -> None:
    """Create a profile."""
    try:
        ProfileStore().create(
            Profile(
                name=name,
                install_dir=dir,
                game_port=port,
                max_players=max_players,
                start_map=start_map,
                mapcycle=[start_map],
                hostname=hostname,
                lan_only=lan_only,
            )  # fmt: skip
        )
    except (ProfileError, ValueError) as e:
        raise _fail(e) from e
    typer.echo(f"Created profile '{name}'.")


@profile_app.command("show")
def profile_show(name: str) -> None:
    """Show a profile as JSON."""
    try:
        typer.echo(ProfileStore().load(name).model_dump_json(indent=2))
    except ProfileError as e:
        raise _fail(e) from e


@profile_app.command("set")
def profile_set(name: str, key: str, value: str) -> None:
    """Change one setting, e.g. `profile set lan hostname "My server"`. Lists use commas."""
    simple = {"install_dir", "bind_ip", "lan_only", "start_map", "hostname", "motd", "extra_cfg"}
    try:
        if key in _INT_KEYS:
            parsed: object = int(value)
        elif key in _LIST_KEYS:
            parsed = [v for v in value.split(",") if v]
        elif key == "lan_only":
            parsed = value.lower() in ("1", "true", "yes", "on")
        elif key in simple:
            parsed = value
        else:
            raise ProfileError(f"Cannot set '{key}' here.")
        ProfileStore().update(name, **{key: parsed})
    except (ProfileError, ValueError) as e:
        raise _fail(e) from e
    typer.echo(f"Updated {key}.")


@profile_app.command("copy")
def profile_copy(
    name: str,
    new_name: str,
    dir: Annotated[Path, typer.Option("--dir", help="Install folder for the copy.")],
) -> None:
    """Copy a profile's settings to a new profile."""
    try:
        ProfileStore().copy(name, new_name, dir)
    except ProfileError as e:
        raise _fail(e) from e
    typer.echo(f"Copied '{name}' to '{new_name}'.")


@profile_app.command("delete")
def profile_delete(name: str, yes: Annotated[bool, typer.Option("--yes")] = False) -> None:
    """Delete a profile (server files are left alone)."""
    if not yes:
        typer.confirm(f"Delete profile '{name}'? Server files are not touched.", abort=True)
    try:
        ProfileStore().delete(name)
    except ProfileError as e:
        raise _fail(e) from e
    typer.echo(f"Deleted '{name}'.")


@profile_app.command("apply")
def profile_apply(name: str) -> None:
    """Write server.cfg, mapcycle.txt and motd.txt, and print the launch line."""
    try:
        profile = ProfileStore().load(name)
        for path in write_config(profile, get_rcon_password(profile)):
            typer.echo(f"Wrote {path}")
        typer.echo("Launch: " + " ".join(launch_command(profile)))
    except (ProfileError, FileNotFoundError) as e:
        raise _fail(e) from e


def _server_action(name: str, action: str) -> None:
    store, mgr = ProfileStore(), ProcessManager()
    try:
        p = store.load(name)
        if action != "stop":
            p = store.ensure_rcon(p)
        others = [store.load(n) for n in store.list()]
        st = getattr(mgr, action)(p, *([others] if action != "stop" else []))
    except (ProfileError, ProcessError) as e:
        raise _fail(e) from e
    typer.echo(f"{name}: {'running, pid ' + str(st.pid) if st.running else 'stopped'}")


@app.command()
def start(name: str) -> None:
    """Start a server. It keeps running after this command ends."""
    _server_action(name, "start")


@app.command()
def stop(name: str) -> None:
    """Stop a server."""
    _server_action(name, "stop")


@app.command()
def restart(name: str) -> None:
    """Restart a server."""
    _server_action(name, "restart")


@app.command()
def status() -> None:
    """Show every profile and whether its server is running."""
    mgr = ProcessManager()
    for name in ProfileStore().list():
        st = mgr.status(name)
        typer.echo(f"{name}: {'running, pid ' + str(st.pid) if st.running else 'stopped'}")


@app.command()
def logs(name: str, lines: int = 50) -> None:
    """Show the last lines of a server's log."""
    for line in ProcessManager().tail_log(name, lines):
        typer.echo(line)


@app.command()
def rcon(name: str, command: Annotated[list[str], typer.Argument(help="Console command")]) -> None:
    """Run a console command on a running server, e.g. `dodsm rcon lan status`."""
    try:
        typer.echo(run_command(ProfileStore().load(name), " ".join(command)))
    except (ProfileError, RconError) as e:
        raise _fail(e) from e


@app.command("app")
def desktop_app(
    port: int = typer.Option(8765, help="Local port for the app's web server."),
) -> None:
    """Open the desktop window (hides to the tray when closed; servers keep running)."""
    from dodsm.desktop import already_running, run_desktop

    if already_running(port):
        typer.echo("DoD:S Server Manager is already running (look for the tray icon).")
        raise typer.Exit(0)
    run_desktop(port)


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
    web = create_app()
    SupervisorThread(web.state.supervisor).start()
    uvicorn.run(web, host="127.0.0.1", port=port, log_level="warning")
