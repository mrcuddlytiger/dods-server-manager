"""Maps, backups and updates on the profile page. Thin wrapper over the services."""

from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from dodsm.services import backup, dialogs, maps, updates
from dodsm.services.install import install_server
from dodsm.services.profiles import Profile, ProfileError
from dodsm.services.steamcmd import InstallError
from dodsm.web.routes.profiles import _store, read_form

router = APIRouter()


def _back(name: str, anchor: str, notice: str = "", error: str = "") -> RedirectResponse:
    q = f"?maint_error={quote(error)}" if error else f"?maint_notice={quote(notice)}"
    return RedirectResponse(f"/profiles/{name}{q}#{anchor}", status_code=303)


def _load(request: Request, name: str) -> Profile:
    try:
        return _store(request).load(name)
    except ProfileError as e:
        raise HTTPException(404, str(e)) from e


@router.post("/profiles/{name}/maps/add")
async def add_map(request: Request, name: str) -> Response:
    await read_form(request)
    p = _load(request, name)
    chosen = await run_in_threadpool(dialogs.pick_file, "", "Map files", "*.bsp")
    if not chosen:
        return _back(name, "maps", notice="No file chosen.")
    from pathlib import Path

    try:
        target = maps.add_map(p, Path(chosen))
    except maps.MapError as e:
        return _back(name, "maps", error=str(e))
    return _back(name, "maps", notice=f"Added {target.stem}. Add it to the map cycle to use it.")


@router.post("/profiles/{name}/maps/remove/{map_name}")
async def remove_map(request: Request, name: str, map_name: str) -> Response:
    await read_form(request)
    try:
        maps.remove_custom_map(_load(request, name), map_name)
    except maps.MapError as e:
        return _back(name, "maps", error=str(e))
    return _back(name, "maps", notice=f"Removed {map_name}.")


@router.post("/profiles/{name}/backups/create")
async def create_backup(request: Request, name: str) -> Response:
    await read_form(request)
    p = _load(request, name)
    path = await run_in_threadpool(backup.create_backup, p, request.app.state.manager.data_dir)
    return _back(name, "backups", notice=f"Backup saved ({path.name}).")


@router.post("/profiles/{name}/backups/restore")
async def restore_backup(request: Request, name: str) -> Response:
    form = await read_form(request)
    _load(request, name)
    data_dir = request.app.state.manager.data_dir
    chosen = next(
        (b for b in backup.list_backups(name, data_dir) if b.path.stem == form.get("backup")), None
    )
    if chosen is None:
        return _back(name, "backups", error="That backup no longer exists.")
    try:
        backup.restore_backup(_store(request), name, chosen.path)
    except (backup.BackupError, ProfileError) as e:
        return _back(name, "backups", error=str(e))
    return _back(name, "backups", notice="Restored. Restart the server to use the restored files.")


@router.post("/profiles/{name}/updates/check")
async def check(request: Request, name: str) -> Response:
    await read_form(request)
    p = _load(request, name)
    try:
        status = await run_in_threadpool(updates.check_update, p.install_dir)
    except InstallError as e:
        return _back(name, "updates", error=str(e))
    request.app.state.supervisor.latest_build = status.latest
    if status.latest is None:
        return _back(name, "updates", error="Could not read the latest version from Steam.")
    if status.available:
        return _back(
            name,
            "updates",
            notice=f"Update available (build {status.installed} to {status.latest}).",
        )
    return _back(name, "updates", notice=f"Up to date (build {status.installed}).")


@router.post("/profiles/{name}/updates/apply")
async def apply(request: Request, name: str) -> Response:
    await read_form(request)
    p = _load(request, name)
    app = request.app
    mgr, store = app.state.manager, _store(request)

    def work(progress):
        was_running = mgr.status(name).running
        if was_running:
            progress("Stopping the server for the update")
            mgr.stop(p)
        progress("Saving a backup of the config first")
        backup.create_backup(p, mgr.data_dir)
        install_server(p.install_dir, progress=progress)
        if was_running:
            progress("Starting the server again")
            mgr.start(store.ensure_rcon(store.load(name)), [store.load(n) for n in store.list()])
        progress("Update complete.")

    app.state.jobs.start(name, work)
    return RedirectResponse(f"/wizard/install/{name}", status_code=303)
