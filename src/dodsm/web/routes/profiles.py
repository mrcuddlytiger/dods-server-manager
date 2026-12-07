"""Profile pages. Thin wrapper: all logic is in dodsm.services.profiles / config."""

import hmac
from pathlib import Path
from urllib.parse import parse_qs, quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from dodsm.services.addons import (
    installed_addons,
    load_catalog,
    map_voting_enabled,
    waypoints_dir,
)
from dodsm.services.backup import list_backups
from dodsm.services.config import launch_args, write_config
from dodsm.services.firewall import cleanup_on_delete, exposure_warnings, rule_exists
from dodsm.services.maps import STOCK_MAPS, list_maps, mapcycle_problems
from dodsm.services.netinfo import lan_interfaces
from dodsm.services.process import ProcessError
from dodsm.services.profiles import (
    Profile,
    ProfileError,
    ProfileStore,
    get_rcon_password,
    set_rcon_password,
)
from dodsm.services.setup import join_address
from dodsm.services.updates import installed_build

router = APIRouter()


async def read_form(request: Request) -> dict[str, str]:
    """Parse a urlencoded body and check the CSRF token (state-changing requests only)."""
    raw = parse_qs((await request.body()).decode("utf-8"), keep_blank_values=True)
    form = {k: v[0] for k, v in raw.items()}
    sent = request.headers.get("X-CSRF-Token") or form.get("csrf", "")
    if not hmac.compare_digest(sent, request.app.state.token):
        raise HTTPException(403, "Missing or wrong session token.")
    return form


def addon_rows(profile: Profile) -> list[dict]:
    have = installed_addons(profile)
    return [{"a": a, "installed": have.get(k), "key": k} for k, a in load_catalog().items()]


def voting_state(profile: Profile) -> bool | None:
    """None when SourceMod is not installed, otherwise whether map voting is on."""
    return map_voting_enabled(profile) if "sourcemod" in installed_addons(profile) else None


def _lines(text: str) -> list[str]:
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def form_to_settings(form: dict[str, str]) -> dict:
    """Turn submitted form text into Profile fields (pydantic does the validation)."""
    settings: dict = {
        "install_dir": Path(form.get("install_dir", "").strip() or "."),
        "bind_ip": form.get("bind_ip", "").strip() or None,
        "lan_only": form.get("lan_only") == "on",
        "start_map": form.get("start_map", "").strip(),
        "mapcycle": _lines(form.get("mapcycle", "")),
        "hostname": form.get("hostname", "").strip(),
        "motd": form.get("motd", ""),
        "extra_cfg": form.get("extra_cfg", ""),
        "extra_args": _lines(form.get("extra_args", "")),
        "restart": {
            "auto_on_crash": form.get("auto_on_crash") == "on",
            "daily_at": form.get("daily_at", "").strip() or None,
        },
    }
    for key in ("game_port", "max_players"):
        try:
            settings[key] = int(form.get(key, ""))
        except ValueError:
            raise ProfileError(f"{key.replace('_', ' ').capitalize()} must be a number.") from None
    return settings


def _render(request: Request, name: str, ctx: dict, status: int = 200) -> HTMLResponse:
    app = request.app
    ctx = {
        "version": app.state.version, "token": app.state.token,
        "stock_maps": sorted(STOCK_MAPS), **ctx,
    }  # fmt: skip
    profile = ctx.get("p")
    if isinstance(profile, Profile) and not ctx.get("is_new") and "head" not in ctx:
        ctx["head"] = {  # status, address and controls for the server header
            "run": app.state.manager.status(profile.name),
            "address": join_address(profile),
        }
    return app.state.templates.TemplateResponse(request, name, ctx, status_code=status)


def _store(request: Request) -> ProfileStore:
    return request.app.state.profiles


@router.get("/profiles/new", response_class=HTMLResponse)
def new_form(request: Request) -> HTMLResponse:
    blank = Profile(name="new-server", install_dir=Path("C:/DoDServers/new-server"))
    return _render(request, "profile_form.html", {"p": blank, "is_new": True, "error": None})


@router.post("/profiles")
async def create(request: Request) -> Response:
    form = await read_form(request)
    try:
        profile = Profile(name=form.get("name", "").strip(), **form_to_settings(form))
        _store(request).create(profile)
    except (ProfileError, ValueError) as e:
        draft = Profile.model_construct(name=form.get("name", ""), **form_to_settings_safe(form))
        return _render(
            request, "profile_form.html", {"p": draft, "is_new": True, "error": str(e)}, 422
        )
    return RedirectResponse(f"/profiles/{profile.name}", status_code=303)


def form_to_settings_safe(form: dict[str, str]) -> dict:
    """Best-effort settings for re-showing a form after an error (no validation)."""
    try:
        return form_to_settings(form)
    except ProfileError:
        return {"install_dir": Path(form.get("install_dir", ""))}


def detail_context(request: Request, p: Profile, **extra) -> dict:
    """Everything the profile page needs. Used for the normal page and for error re-renders."""
    manager = request.app.state.manager
    ctx = {
        "p": p, "is_new": False, "error": None, "saved": False, "applied": [],
        "run_error": "", "addon_notice": "", "addon_error": "", "net_notice": "",
        "net_error": "", "maint_notice": "", "maint_error": "",
        "has_password": get_rcon_password(p) is not None,
        "launch": " ".join(launch_args(p)),
        "run": manager.status(p.name),
        "log": manager.tail_log(p.name, 15),
        "addon_rows": addon_rows(p),
        "maps": list_maps(p),
        "map_problems": mapcycle_problems(p),
        "backups": list_backups(p.name, manager.data_dir),
        "installed_build": installed_build(p.install_dir),
        "latest_build": request.app.state.supervisor.latest_build,
        "interfaces": lan_interfaces(),
        "warnings": exposure_warnings(p),
        "fw_rule": rule_exists(p),
        "rcbot": next((a for a in p.addons if a.name == "rcbot2"), None),
        "voting": voting_state(p),
        "waypoints": str(waypoints_dir(p)),
    }  # fmt: skip
    ctx.update(extra)
    return ctx


@router.get("/profiles/{name}", response_class=HTMLResponse)
def detail(
    request: Request,
    name: str,
    saved: str = "",
    applied: str = "",
    run_error: str = "",
    addon_notice: str = "",
    addon_error: str = "",
    net_notice: str = "",
    net_error: str = "",
    maint_notice: str = "",
    maint_error: str = "",
) -> HTMLResponse:
    try:
        p = _store(request).load(name)
    except ProfileError as e:
        raise HTTPException(404, str(e)) from e
    return _render(
        request,
        "profile_form.html",
        detail_context(
            request, p, saved=bool(saved), applied=applied.split("|") if applied else [],
            run_error=run_error, addon_notice=addon_notice, addon_error=addon_error,
            net_notice=net_notice, net_error=net_error,
            maint_notice=maint_notice, maint_error=maint_error,
        ),
    )  # fmt: skip


@router.post("/profiles/{name}")
async def save(request: Request, name: str) -> Response:
    form = await read_form(request)
    store = _store(request)
    try:
        profile = store.update(name, **form_to_settings(form))
        if form.get("rcon_password"):
            ref = set_rcon_password(profile, form["rcon_password"])
            store.update(name, rcon_secret=ref)
    except ProfileError as e:
        current = store.load(name)
        return _render(
            request,
            "profile_form.html",
            detail_context(request, current, error=str(e)),
            422,
        )
    return RedirectResponse(f"/profiles/{name}?saved=1", status_code=303)


@router.post("/profiles/{name}/apply")
async def apply(request: Request, name: str) -> Response:
    await read_form(request)
    try:
        p = _store(request).load(name)
        paths = write_config(p, get_rcon_password(p))
    except ProfileError as e:
        raise HTTPException(404, str(e)) from e
    return RedirectResponse(
        f"/profiles/{name}?applied={'|'.join(x.name for x in paths)}", status_code=303
    )


@router.post("/profiles/{name}/copy")
async def copy(request: Request, name: str) -> Response:
    form = await read_form(request)
    try:
        new = _store(request).copy(
            name, form.get("new_name", "").strip(), Path(form.get("new_dir", "").strip() or ".")
        )
    except (ProfileError, ValueError) as e:
        raise HTTPException(400, str(e)) from e
    return RedirectResponse(f"/profiles/{new.name}", status_code=303)


@router.post("/profiles/{name}/delete")
async def delete(request: Request, name: str) -> Response:
    await read_form(request)
    try:
        profile = _store(request).load(name)
        note = await run_in_threadpool(cleanup_on_delete, profile)
        _store(request).delete(name)
    except ProfileError as e:
        raise HTTPException(404, str(e)) from e
    return RedirectResponse(f"/?notice={quote(note)}" if note else "/", status_code=303)


def perform_action(app, name: str, action: str) -> None:
    """Start, stop or restart a server. Blocking: call from a worker thread."""
    store, mgr = app.state.profiles, app.state.manager
    p = store.load(name)
    others = [store.load(n) for n in store.list()]
    if action != "stop":
        p = store.ensure_rcon(p)
    getattr(mgr, action)(p, *([others] if action != "stop" else []))


@router.post("/profiles/{name}/{action}")
async def run_action(request: Request, name: str, action: str) -> Response:
    if action not in ("start", "stop", "restart"):
        raise HTTPException(404)
    await read_form(request)
    try:
        await run_in_threadpool(perform_action, request.app, name, action)
    except ProfileError as e:
        raise HTTPException(404, str(e)) from e
    except ProcessError as e:
        from urllib.parse import quote

        return RedirectResponse(f"/profiles/{name}?run_error={quote(str(e))}", status_code=303)
    return RedirectResponse(f"/profiles/{name}", status_code=303)
