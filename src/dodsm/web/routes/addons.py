"""Add-on actions on the profile page. Thin wrapper over dodsm.services.addons."""

from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from dodsm.services import addons as svc
from dodsm.services.profiles import Profile, ProfileError
from dodsm.services.rcon import RconError
from dodsm.web.routes.profiles import _store, read_form

router = APIRouter()


def _back(name: str, notice: str = "", error: str = "") -> RedirectResponse:
    q = f"?addon_notice={quote(notice)}" if notice else ""
    q = f"?addon_error={quote(error)}" if error else q
    return RedirectResponse(f"/profiles/{name}{q}#addons", status_code=303)


def _load(request: Request, name: str) -> Profile:
    try:
        return _store(request).load(name)
    except ProfileError as e:
        raise HTTPException(404, str(e)) from e


@router.post("/profiles/{name}/addons/install/{addon}")
async def install(request: Request, name: str, addon: str) -> Response:
    form = await read_form(request)
    p = _load(request, name)
    try:
        await run_in_threadpool(
            svc.install_addon, p, _store(request), addon, lambda _: None,
            form.get("accept") == "on",
        )  # fmt: skip
    except (svc.AddonError, ProfileError) as e:
        return _back(name, error=str(e))
    return _back(name, notice=f"Installed {addon}. Restart the server to load it.")


@router.post("/profiles/{name}/addons/remove/{addon}")
async def remove(request: Request, name: str, addon: str) -> Response:
    await read_form(request)
    p = _load(request, name)
    try:
        svc.remove_addon(p, _store(request), addon)
    except (svc.AddonError, ProfileError) as e:
        return _back(name, error=str(e))
    return _back(name, notice=f"Removed {addon}. Restart the server to unload it.")


@router.post("/profiles/{name}/addons/bots")
async def bots(request: Request, name: str) -> Response:
    form = await read_form(request)
    p = _load(request, name)
    try:
        count = int(form.get("bots", ""))
        specs = [
            {**a.model_dump(), "bots": count, "supermode": form.get("hard") == "on"}
            if a.name == "rcbot2"
            else a.model_dump()
            for a in p.addons
        ]
        _store(request).update(name, addons=specs)
    except (ValueError, ProfileError) as e:
        return _back(name, error=f"Bot settings not saved: {e}")
    return _back(name, notice="Bot settings saved. They apply the next time the server starts.")


@router.post("/profiles/{name}/addons/voting")
async def voting(request: Request, name: str) -> Response:
    form = await read_form(request)
    p = _load(request, name)
    try:
        svc.set_map_voting(p, form.get("enabled") == "on")
    except svc.AddonError as e:
        return _back(name, error=str(e))
    return _back(name, notice="Map voting updated. Restart the server to apply it.")


@router.post("/profiles/{name}/addons/waypoints")
async def waypoints(request: Request, name: str) -> Response:
    await read_form(request)
    p = _load(request, name)
    svc.open_folder(svc.waypoints_dir(p))
    return _back(name, notice=f"Opened {svc.waypoints_dir(p)}")


@router.post("/profiles/{name}/addons/verify")
async def verify(request: Request, name: str) -> Response:
    await read_form(request)
    p = _load(request, name)
    if not request.app.state.manager.status(name).running:
        return _back(name, error="Start the server first; add-ons are checked on a running server.")
    try:
        checks = await run_in_threadpool(svc.verify_addons, p)
    except RconError as e:
        return _back(name, error=str(e))
    text = "; ".join(f"{c.name}: {'OK' if c.ok else 'PROBLEM'} ({c.detail})" for c in checks)
    bad = any(not c.ok for c in checks)
    return _back(name, error=text) if bad else _back(name, notice=text or "No add-ons installed.")
