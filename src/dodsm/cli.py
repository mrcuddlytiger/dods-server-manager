"""Typer CLI. Thin wrapper over dodsm.services."""

import threading
import webbrowser
from pathlib import Path
from typing import Annotated

import typer
import uvicorn

from dodsm import __version__
from dodsm.app import create_app
from dodsm.services import addons as addon_svc
from dodsm.services import backup as backup_svc
from dodsm.services import firewall as firewall_svc
from dodsm.services import maps as map_svc
from dodsm.services import updates as update_svc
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
from dodsm.services.winproc import hide_windows_of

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
        store = ProfileStore()
        note = firewall_svc.cleanup_on_delete(store.load(name))
        store.delete(name)
    except ProfileError as e:
        raise _fail(e) from e
    if note:
        typer.secho(note, fg=typer.colors.YELLOW)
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
    if action != "stop" and st.running and st.pid:
        hide_windows_of(st.pid, timeout=20)  # this command exits, so do the hiding here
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


addon_app = typer.Typer(help="Install and manage add-ons.", no_args_is_help=True)
app.add_typer(addon_app, name="addon")


def _addon_call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except (ProfileError, addon_svc.AddonError, InstallError) as e:
        raise _fail(e) from e


@addon_app.command("list")
def addon_list(name: str) -> None:
    """Show the catalog and what is installed in a profile."""
    p = _addon_call(ProfileStore().load, name)
    have = addon_svc.installed_addons(p)
    for key, a in addon_svc.load_catalog().items():
        mark = f"installed {have[key]}" if key in have else "not installed"
        extra = " (optional, needs a disclaimer)" if a.opt_in else ""
        typer.echo(f"{key}: {a.title} {a.version} - {mark}{extra}")


@addon_app.command("install")
def addon_install(
    name: str,
    addon: str,
    accept_disclaimer: Annotated[bool, typer.Option("--accept-disclaimer")] = False,
) -> None:
    """Install an add-on (and what it needs). SourceMod shows a disclaimer first."""
    store = ProfileStore()
    cat = addon_svc.load_catalog()
    if addon in cat and cat[addon].opt_in and not accept_disclaimer:
        typer.echo(cat[addon].disclaimer)
        typer.confirm("Install it anyway?", abort=True)
        accept_disclaimer = True
    _addon_call(
        addon_svc.install_addon, store.load(name), store, addon, typer.echo, accept_disclaimer
    )


@addon_app.command("remove")
def addon_remove(name: str, addon: str) -> None:
    """Remove an add-on's files."""
    store = ProfileStore()
    _addon_call(addon_svc.remove_addon, store.load(name), store, addon)
    typer.echo(f"Removed {addon}.")


@addon_app.command("bots")
def addon_bots(
    name: str, count: int, hard: Annotated[bool, typer.Option("--hard/--normal")] = False
) -> None:
    """Set how many RCBot2 bots the server keeps, and hard mode. Applied on next start."""
    store = ProfileStore()
    p = _addon_call(store.load, name)
    if "rcbot2" not in addon_svc.installed_addons(p):
        raise _fail(addon_svc.AddonError("RCBot2 is not installed in this profile."))
    specs = [
        {**a.model_dump(), "bots": count, "supermode": hard}
        if a.name == "rcbot2"
        else a.model_dump()
        for a in p.addons
    ]
    try:
        store.update(name, addons=specs)
    except ProfileError as e:
        raise _fail(e) from e
    typer.echo(f"{count} bots, {'hard' if hard else 'normal'} mode.")


@addon_app.command("waypoints")
def addon_waypoints(name: str, file: Path) -> None:
    """Copy an RCBot2 waypoint file (.rcw) into the server's waypoint folder."""
    p = _addon_call(ProfileStore().load, name)
    typer.echo(f"Copied to {_addon_call(addon_svc.add_waypoint_file, p, file)}")


@addon_app.command("verify")
def addon_verify(name: str) -> None:
    """Ask the running server whether its add-ons are loaded."""
    p = _addon_call(ProfileStore().load, name)
    checks = addon_svc.verify_addons(p)
    if not checks:
        typer.echo("No add-ons installed.")
    for c in checks:
        typer.echo(f"{c.name}: {'OK' if c.ok else 'PROBLEM'} - {c.detail}")
    if any(not c.ok for c in checks):
        raise typer.Exit(1)


maps_app = typer.Typer(help="Maps on a server.", no_args_is_help=True)
app.add_typer(maps_app, name="maps")


@maps_app.command("list")
def maps_list(name: str) -> None:
    """List maps the server can load, and problems with the map cycle."""
    try:
        p = ProfileStore().load(name)
    except ProfileError as e:
        raise _fail(e) from e
    for m in map_svc.list_maps(p):
        typer.echo(f"{m.name}  {m.size_mb} MB{'  (custom)' if m.custom else ''}")
    for problem in map_svc.mapcycle_problems(p):
        typer.secho(f"Problem: {problem}", fg=typer.colors.YELLOW)


@maps_app.command("add")
def maps_add(name: str, file: Path, overwrite: bool = False) -> None:
    """Copy a custom map (.bsp) into the server."""
    try:
        target = map_svc.add_map(ProfileStore().load(name), file, overwrite)
    except (ProfileError, map_svc.MapError) as e:
        raise _fail(e) from e
    typer.echo(
        f"Added {target.stem}. Add it to the map cycle with: dodsm profile set {name} mapcycle ..."
    )


@maps_app.command("remove")
def maps_remove(name: str, map_name: str) -> None:
    """Remove a custom map (stock maps cannot be removed)."""
    try:
        map_svc.remove_custom_map(ProfileStore().load(name), map_name)
    except (ProfileError, map_svc.MapError) as e:
        raise _fail(e) from e
    typer.echo(f"Removed {map_name}.")


backup_app = typer.Typer(help="Config backups.", no_args_is_help=True)
app.add_typer(backup_app, name="backup")


@backup_app.command("create")
def backup_create(name: str) -> None:
    """Back up the profile and its config files (passwords are not included)."""
    try:
        typer.echo(backup_svc.create_backup(ProfileStore().load(name)))
    except ProfileError as e:
        raise _fail(e) from e


@backup_app.command("list")
def backup_list(name: str) -> None:
    for b in backup_svc.list_backups(name):
        typer.echo(f"{b.path.stem}  {b.created:%d %b %Y %H:%M}  {b.size_kb} KB")


@backup_app.command("restore")
def backup_restore(name: str, backup: str) -> None:
    """Restore a backup by its id (see `backup list`)."""
    found = next((b for b in backup_svc.list_backups(name) if b.path.stem == backup), None)
    if found is None:
        raise _fail(backup_svc.BackupError(f"No backup '{backup}'. See: dodsm backup list {name}"))
    try:
        backup_svc.restore_backup(ProfileStore(), name, found.path)
    except (ProfileError, backup_svc.BackupError) as e:
        raise _fail(e) from e
    typer.echo("Restored. Restart the server to use the restored files.")


@app.command()
def update(name: str, apply: Annotated[bool, typer.Option("--apply")] = False) -> None:
    """Check for a newer DoD:S server build; with --apply, update (the server must be stopped)."""
    store, mgr = ProfileStore(), ProcessManager()
    try:
        p = store.load(name)
        status = update_svc.check_update(p.install_dir)
    except (ProfileError, InstallError) as e:
        raise _fail(e) from e
    typer.echo(f"installed build {status.installed}, latest {status.latest}")
    if not status.available:
        typer.echo("Up to date." if status.latest else "Could not read the latest version.")
        return
    if not apply:
        typer.echo(f"Update available. Run: dodsm update {name} --apply")
        return
    if mgr.status(name).running:
        raise _fail(ProcessError(f"Stop '{name}' first (dodsm stop {name}), then update."))
    backup_svc.create_backup(p)
    try:
        install_server(p.install_dir, progress=typer.echo)
    except InstallError as e:
        raise _fail(e) from e


firewall_app = typer.Typer(help="Windows Firewall rule for a server.", no_args_is_help=True)
app.add_typer(firewall_app, name="firewall")


@firewall_app.command("status")
def firewall_status(name: str) -> None:
    """Show whether the rule exists, and any exposure warnings."""
    try:
        p = ProfileStore().load(name)
    except ProfileError as e:
        raise _fail(e) from e
    state = firewall_svc.rule_exists(p)
    typer.echo({True: "rule in place", False: "no rule", None: "could not check"}[state])
    for w in firewall_svc.exposure_warnings(p):
        typer.secho(f"Warning: {w}", fg=typer.colors.YELLOW)


@firewall_app.command("apply")
def firewall_apply(name: str, yes: Annotated[bool, typer.Option("--yes")] = False) -> None:
    """Allow the game port (UDP+TCP) from your local network only. Asks Windows for permission."""
    try:
        p = ProfileStore().load(name)
        if not yes:
            typer.echo(firewall_svc.add_script(p))
            typer.confirm(
                "Add these Windows Firewall rules? Windows will ask for permission.", abort=True
            )
        firewall_svc.apply_rule(p)
    except (ProfileError, firewall_svc.FirewallError) as e:
        raise _fail(e) from e
    typer.echo("Firewall rule added.")


@firewall_app.command("remove")
def firewall_remove(name: str) -> None:
    """Remove the rule again. Asks Windows for permission."""
    try:
        firewall_svc.delete_rule(ProfileStore().load(name))
    except (ProfileError, firewall_svc.FirewallError) as e:
        raise _fail(e) from e
    typer.echo("Firewall rule removed.")


@app.command()
def shortcut(
    start_menu: Annotated[
        bool, typer.Option("--start-menu", help="Put it in the Start menu.")
    ] = False,
) -> None:
    """Create a shortcut that opens the app without a console window (default: Desktop)."""
    from dodsm.services import shortcut as shortcut_svc

    try:
        path = shortcut_svc.create_shortcut("Programs" if start_menu else "Desktop")
    except shortcut_svc.ShortcutError as e:
        raise _fail(e) from e
    typer.echo(f"Created {path}")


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
    web = create_app(check_updates=True)
    SupervisorThread(web.state.supervisor).start()
    uvicorn.run(web, host="127.0.0.1", port=port, log_level="warning")
